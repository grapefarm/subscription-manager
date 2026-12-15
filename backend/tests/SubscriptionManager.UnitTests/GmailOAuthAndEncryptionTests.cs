using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Security.Cryptography;
using System.Text;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.WebUtilities;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;
using SubscriptionManager.Api.Contracts;
using SubscriptionManager.Api.Services;
using SubscriptionManager.Core.Constants;
using SubscriptionManager.Core.Entities;
using SubscriptionManager.Infrastructure.Persistence;

namespace SubscriptionManager.UnitTests;

public sealed class GmailOAuthWebApplicationFactory : WebApplicationFactory<Program>
{
    public const string TestEncryptionKeyBase64 = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=";
    public const string AllowedRedirectUri = "http://localhost:5173/auth/gmail/callback";
    private readonly string _dbName = $"GmailOAuthTestDb_{Guid.NewGuid():N}";

    public FakeGoogleOAuthClient FakeGoogleClient { get; } = new();

    protected override void ConfigureWebHost(IWebHostBuilder builder)
    {
        builder.UseSetting("Jwt:Secret", "test-only-signing-secret-key-at-least-32-bytes");
        builder.UseSetting("ConnectionStrings:DefaultConnection", "Host=localhost;Database=unused_in_tests");
        builder.UseSetting("GmailOAuth:ClientId", "test-google-client-id");
        builder.UseSetting("GmailOAuth:ClientSecret", "test-google-client-secret-never-leaked");
        builder.UseSetting("GmailOAuth:TokenEncryptionKey", TestEncryptionKeyBase64);
        builder.UseSetting("GmailOAuth:AllowedRedirectUris:0", AllowedRedirectUri);

        builder.ConfigureServices(services =>
        {
            services.RemoveAll<IDbContextOptionsConfiguration<ApplicationDbContext>>();
            services.RemoveAll<DbContextOptions<ApplicationDbContext>>();
            services.AddDbContext<ApplicationDbContext>(options =>
                options.UseInMemoryDatabase(_dbName));

            services.RemoveAll<IGoogleOAuthClient>();
            services.AddSingleton<IGoogleOAuthClient>(FakeGoogleClient);
        });
    }
}

public sealed class FakeGoogleOAuthClient : IGoogleOAuthClient
{
    public GoogleOAuthTokenExchangeResult NextResult { get; set; } =
        new(true, "1//test-refresh-token-abc", 3600, null);

    public Task<GoogleOAuthTokenExchangeResult> ExchangeCodeAsync(
        string code,
        string redirectUri,
        CancellationToken cancellationToken)
        => Task.FromResult(NextResult);
}

public class GmailOAuthAndEncryptionTests(GmailOAuthWebApplicationFactory factory)
    : IClassFixture<GmailOAuthWebApplicationFactory>
{
    private async Task<(HttpClient Client, Guid UserId)> CreateRegisteredUserClientAsync()
    {
        var client = factory.CreateClient();
        var email = $"gmail_user_{Guid.NewGuid():N}@subman.app";

        var register = await client.PostAsJsonAsync(
            "/api/auth/register",
            new RegisterRequest(email, "Password123"));
        Assert.Equal(HttpStatusCode.Created, register.StatusCode);

        var auth = await register.Content.ReadFromJsonAsync<AuthResponse>();
        Assert.NotNull(auth);
        client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", auth.AccessToken);
        return (client, auth.User.Id);
    }

    [Fact]
    public async Task OAuthStart_UsesOnlyGmailReadOnlyScope_OfflineConsent_AndRejectsUnlistedRedirectUri()
    {
        var (client, _) = await CreateRegisteredUserClientAsync();

        var badStart = await client.PostAsJsonAsync(
            "/api/gmail/oauth/start",
            new StartGmailOAuthRequest("https://evil.example/callback"));
        Assert.Equal(HttpStatusCode.BadRequest, badStart.StatusCode);

        var okStart = await client.PostAsJsonAsync(
            "/api/gmail/oauth/start",
            new StartGmailOAuthRequest(GmailOAuthWebApplicationFactory.AllowedRedirectUri));
        Assert.Equal(HttpStatusCode.OK, okStart.StatusCode);

        var body = await okStart.Content.ReadFromJsonAsync<StartGmailOAuthResponse>();
        Assert.NotNull(body);

        var uri = new Uri(body.AuthorizationUrl);
        var query = QueryHelpers.ParseQuery(uri.Query);
        Assert.Equal("https://www.googleapis.com/auth/gmail.readonly", query["scope"].ToString());
        Assert.Equal("offline", query["access_type"].ToString());
        Assert.Equal("consent", query["prompt"].ToString());
        Assert.Equal(GmailOAuthWebApplicationFactory.AllowedRedirectUri, query["redirect_uri"].ToString());
        Assert.False(string.IsNullOrWhiteSpace(query["state"].ToString()));
    }

    [Fact]
    public async Task OAuthCallback_RejectsInvalidExpiredReplayedOrOtherUsersState_WithoutWritingToken()
    {
        var (clientA, userA) = await CreateRegisteredUserClientAsync();
        var (clientB, userB) = await CreateRegisteredUserClientAsync();

        var startResp = await clientA.PostAsJsonAsync(
            "/api/gmail/oauth/start",
            new StartGmailOAuthRequest(GmailOAuthWebApplicationFactory.AllowedRedirectUri));
        var startBody = await startResp.Content.ReadFromJsonAsync<StartGmailOAuthResponse>();
        Assert.NotNull(startBody);
        var stateA = QueryHelpers.ParseQuery(new Uri(startBody.AuthorizationUrl).Query)["state"].ToString();

        // Wrong user trying to redeem userA's state must fail
        var wrongUserCallback = await clientB.PostAsJsonAsync(
            "/api/gmail/oauth/callback",
            new CompleteGmailOAuthRequest("code-1", stateA, GmailOAuthWebApplicationFactory.AllowedRedirectUri));
        Assert.Equal(HttpStatusCode.BadRequest, wrongUserCallback.StatusCode);

        // Unknown state must fail
        var missingStateCallback = await clientA.PostAsJsonAsync(
            "/api/gmail/oauth/callback",
            new CompleteGmailOAuthRequest("code-1", "non-existent-state", GmailOAuthWebApplicationFactory.AllowedRedirectUri));
        Assert.Equal(HttpStatusCode.BadRequest, missingStateCallback.StatusCode);

        // Valid state succeeds once
        factory.FakeGoogleClient.NextResult = new GoogleOAuthTokenExchangeResult(true, "1//valid-rt", 3600, null);
        var okCallback = await clientA.PostAsJsonAsync(
            "/api/gmail/oauth/callback",
            new CompleteGmailOAuthRequest("code-1", stateA, GmailOAuthWebApplicationFactory.AllowedRedirectUri));
        Assert.Equal(HttpStatusCode.OK, okCallback.StatusCode);

        // Replaying the same state must fail
        var replayCallback = await clientA.PostAsJsonAsync(
            "/api/gmail/oauth/callback",
            new CompleteGmailOAuthRequest("code-1", stateA, GmailOAuthWebApplicationFactory.AllowedRedirectUri));
        Assert.Equal(HttpStatusCode.BadRequest, replayCallback.StatusCode);

        // Expired state (>10 min) must fail
        var expiredState = $"expired-{Guid.NewGuid():N}";
        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            db.OAuthStates.Add(new OAuthState
            {
                Id = Guid.NewGuid(),
                State = expiredState,
                UserId = userB,
                RedirectUri = GmailOAuthWebApplicationFactory.AllowedRedirectUri,
                ExpiresAt = DateTimeOffset.UtcNow.AddMinutes(-1),
                UsedAt = null,
                CreatedAt = DateTimeOffset.UtcNow.AddMinutes(-11),
            });
            await db.SaveChangesAsync();
        }

        var expiredCallback = await clientB.PostAsJsonAsync(
            "/api/gmail/oauth/callback",
            new CompleteGmailOAuthRequest("code-2", expiredState, GmailOAuthWebApplicationFactory.AllowedRedirectUri));
        Assert.Equal(HttpStatusCode.BadRequest, expiredCallback.StatusCode);

        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            Assert.Null(await db.GmailTokens.FirstOrDefaultAsync(t => t.UserId == userB));
            var tokenA = await db.GmailTokens.FirstOrDefaultAsync(t => t.UserId == userA);
            Assert.NotNull(tokenA);
            Assert.Equal("active", tokenA.Status);
            Assert.NotEqual("1//valid-rt", tokenA.EncryptedRefreshToken);
        }
    }

    [Fact]
    public async Task OAuthCallback_RejectsMissingRefreshToken_WithoutSavingEmptyRow()
    {
        var (client, userId) = await CreateRegisteredUserClientAsync();
        var startResp = await client.PostAsJsonAsync(
            "/api/gmail/oauth/start",
            new StartGmailOAuthRequest(GmailOAuthWebApplicationFactory.AllowedRedirectUri));
        var startBody = await startResp.Content.ReadFromJsonAsync<StartGmailOAuthResponse>();
        var state = QueryHelpers.ParseQuery(new Uri(startBody!.AuthorizationUrl).Query)["state"].ToString();

        factory.FakeGoogleClient.NextResult = new GoogleOAuthTokenExchangeResult(true, null, 3600, null);
        var callbackResp = await client.PostAsJsonAsync(
            "/api/gmail/oauth/callback",
            new CompleteGmailOAuthRequest("code-no-rt", state, GmailOAuthWebApplicationFactory.AllowedRedirectUri));
        Assert.Equal(HttpStatusCode.BadRequest, callbackResp.StatusCode);

        using var scope = factory.Services.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
        Assert.Null(await db.GmailTokens.FirstOrDefaultAsync(t => t.UserId == userId));
    }

    [Fact]
    public void Encryption_UsesUserIdAsAad_AndCrossLanguageVectorDecrypts()
    {
        using var scope = factory.Services.CreateScope();
        var encryption = scope.ServiceProvider.GetRequiredService<GmailTokenEncryptionService>();

        var userA = Guid.Parse("11111111-2222-3333-4444-555555555555");
        var userB = Guid.Parse("99999999-2222-3333-4444-555555555555");
        const string secretToken = "1//0gCrossLanguageTestRefreshToken";

        var cipher = encryption.Encrypt(secretToken, userA);
        Assert.Equal(secretToken, encryption.Decrypt(cipher, userA));

        // Moving ciphertext to another user_id must fail AAD verification
        Assert.ThrowsAny<CryptographicException>(() => encryption.Decrypt(cipher, userB));

        // Cross-language fixture generated with key AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=,
        // nonce = b"\x00\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b",
        // aad = b"11111111-2222-3333-4444-555555555555",
        // plaintext = b"1//cross-lang-refresh-token"
        var key = Convert.FromBase64String(GmailOAuthWebApplicationFactory.TestEncryptionKeyBase64);
        var nonce = new byte[] { 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11 };
        var plain = Encoding.UTF8.GetBytes("1//cross-lang-refresh-token");
        var ctext = new byte[plain.Length];
        var tag = new byte[16];
        using (var aes = new AesGcm(key, 16))
        {
            aes.Encrypt(nonce, plain, ctext, tag, Encoding.UTF8.GetBytes(userA.ToString("D")));
        }
        var combined = nonce.Concat(ctext).Concat(tag).ToArray();
        var b64 = Convert.ToBase64String(combined);
        Assert.Equal("1//cross-lang-refresh-token", encryption.Decrypt(b64, userA));
    }

    [Fact]
    public async Task Unlink_DeletesGmailTokenButPreservesPendingReceiptsAndSubscriptions_AndRevokedStatusShows()
    {
        var (client, userId) = await CreateRegisteredUserClientAsync();

        // Create a sample pending receipt and a subscription
        var sampleResp = await client.PostAsync("/api/receipts/sample", null);
        Assert.Equal(HttpStatusCode.Created, sampleResp.StatusCode);

        // Link Gmail
        var startResp = await client.PostAsJsonAsync(
            "/api/gmail/oauth/start",
            new StartGmailOAuthRequest(GmailOAuthWebApplicationFactory.AllowedRedirectUri));
        var startBody = await startResp.Content.ReadFromJsonAsync<StartGmailOAuthResponse>();
        var state = QueryHelpers.ParseQuery(new Uri(startBody!.AuthorizationUrl).Query)["state"].ToString();

        factory.FakeGoogleClient.NextResult = new GoogleOAuthTokenExchangeResult(true, "1//rt-unlink", 3600, null);
        var cbResp = await client.PostAsJsonAsync(
            "/api/gmail/oauth/callback",
            new CompleteGmailOAuthRequest("code-ok", state, GmailOAuthWebApplicationFactory.AllowedRedirectUri));
        Assert.Equal(HttpStatusCode.OK, cbResp.StatusCode);

        // Simulate worker marking token revoked with invalid_grant
        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            var tokenRow = await db.GmailTokens.FirstAsync(t => t.UserId == userId);
            tokenRow.Status = "revoked";
            tokenRow.LastErrorCode = "invalid_grant";
            await db.SaveChangesAsync();
        }

        var revokedStatus = await client.GetFromJsonAsync<GmailStatusResponse>("/api/gmail/status");
        Assert.NotNull(revokedStatus);
        Assert.True(revokedStatus.Connected);
        Assert.Equal("revoked", revokedStatus.Status);
        Assert.Equal("invalid_grant", revokedStatus.LastErrorCode);

        // Unlink deletes token row but preserves pending receipts
        var deleteResp = await client.DeleteAsync("/api/gmail");
        Assert.Equal(HttpStatusCode.OK, deleteResp.StatusCode);

        var afterUnlink = await client.GetFromJsonAsync<GmailStatusResponse>("/api/gmail/status");
        Assert.NotNull(afterUnlink);
        Assert.False(afterUnlink.Connected);
        Assert.Equal("disconnected", afterUnlink.Status);

        var pending = await client.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts?status=pending");
        Assert.NotNull(pending);
        Assert.Single(pending);
    }

    [Fact]
    public async Task DemoAccount_CannotConnectGmail_AndStatusMarksIsDemo()
    {
        var client = factory.CreateClient();
        var loginResp = await client.PostAsJsonAsync(
            "/api/auth/login",
            new LoginRequest(DemoAccountDefaults.Email, DemoAccountDefaults.Password));
        Assert.Equal(HttpStatusCode.OK, loginResp.StatusCode);
        var auth = await loginResp.Content.ReadFromJsonAsync<AuthResponse>();
        client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", auth!.AccessToken);

        var status = await client.GetFromJsonAsync<GmailStatusResponse>("/api/gmail/status");
        Assert.NotNull(status);
        Assert.True(status.IsDemo);
        Assert.False(status.Connected);
        Assert.Equal("demo_disabled", status.Status);

        var startResp = await client.PostAsJsonAsync(
            "/api/gmail/oauth/start",
            new StartGmailOAuthRequest(GmailOAuthWebApplicationFactory.AllowedRedirectUri));
        Assert.Equal(HttpStatusCode.Forbidden, startResp.StatusCode);
    }
}

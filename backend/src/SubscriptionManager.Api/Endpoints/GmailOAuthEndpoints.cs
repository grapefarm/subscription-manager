using System.Security.Claims;
using System.Security.Cryptography;
using Microsoft.AspNetCore.WebUtilities;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;
using SubscriptionManager.Api.Contracts;
using SubscriptionManager.Api.Options;
using SubscriptionManager.Api.Services;
using SubscriptionManager.Core.Constants;
using SubscriptionManager.Core.Entities;
using SubscriptionManager.Infrastructure.Persistence;

namespace SubscriptionManager.Api.Endpoints;

public static class GmailOAuthEndpoints
{
    public const string GmailReadOnlyScope = "https://www.googleapis.com/auth/gmail.readonly";
    private static readonly TimeSpan StateLifetime = TimeSpan.FromMinutes(10);

    public static WebApplication MapGmailOAuthEndpoints(this WebApplication app)
    {
        var group = app.MapGroup("/api/gmail").RequireAuthorization();

        group.MapGet("/status", async (
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            CancellationToken ct) =>
        {
            if (!TryGetUserIdentity(principal, out var userId, out var email))
            {
                return Results.Unauthorized();
            }

            if (IsDemoEmail(email))
            {
                return Results.Ok(new GmailStatusResponse(
                    IsDemo: true,
                    Connected: false,
                    Status: "demo_disabled",
                    LastScannedAt: null,
                    LastErrorCode: null));
            }

            var token = await db.GmailTokens
                .AsNoTracking()
                .FirstOrDefaultAsync(t => t.UserId == userId, ct);

            if (token is null)
            {
                return Results.Ok(new GmailStatusResponse(
                    IsDemo: false,
                    Connected: false,
                    Status: "disconnected",
                    LastScannedAt: null,
                    LastErrorCode: null));
            }

            return Results.Ok(new GmailStatusResponse(
                IsDemo: false,
                Connected: true,
                Status: token.Status,
                LastScannedAt: token.LastScannedAt,
                LastErrorCode: token.LastErrorCode));
        });

        group.MapPost("/oauth/start", async (
            StartGmailOAuthRequest request,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            IOptions<GmailOAuthOptions> options,
            IConfiguration configuration,
            IHostEnvironment env,
            CancellationToken ct) =>
        {
            if (!TryGetUserIdentity(principal, out var userId, out var email))
            {
                return Results.Unauthorized();
            }

            if (IsDemoEmail(email))
            {
                return Results.StatusCode(StatusCodes.Status403Forbidden);
            }

            var redirectUri = request.RedirectUri?.Trim() ?? string.Empty;
            var allowedUris = ResolveAllowedRedirectUris(options.Value, configuration, env);
            if (!allowedUris.Contains(redirectUri, StringComparer.Ordinal))
            {
                return Results.BadRequest(new { message = "Redirect URI 不在允許清單中。" });
            }

            var clientId = ResolveClientId(options.Value, configuration);
            if (string.IsNullOrWhiteSpace(clientId))
            {
                return Results.BadRequest(new { message = "Gmail OAuth 尚未設定。" });
            }

            var state = WebEncoders.Base64UrlEncode(RandomNumberGenerator.GetBytes(32));
            var now = DateTimeOffset.UtcNow;

            db.OAuthStates.Add(new OAuthState
            {
                Id = Guid.NewGuid(),
                State = state,
                UserId = userId,
                RedirectUri = redirectUri,
                ExpiresAt = now.Add(StateLifetime),
                UsedAt = null,
                CreatedAt = now,
            });
            await db.SaveChangesAsync(ct);

            var queryParams = new Dictionary<string, string?>
            {
                ["client_id"] = clientId,
                ["redirect_uri"] = redirectUri,
                ["response_type"] = "code",
                ["scope"] = GmailReadOnlyScope,
                ["access_type"] = "offline",
                ["prompt"] = "consent",
                ["state"] = state,
            };

            var authorizationUrl = QueryHelpers.AddQueryString(
                "https://accounts.google.com/o/oauth2/v2/auth",
                queryParams);

            return Results.Ok(new StartGmailOAuthResponse(authorizationUrl));
        });

        group.MapPost("/oauth/callback", async (
            CompleteGmailOAuthRequest request,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            IOptions<GmailOAuthOptions> options,
            IConfiguration configuration,
            IHostEnvironment env,
            IGoogleOAuthClient googleOAuthClient,
            GmailTokenEncryptionService encryptionService,
            CancellationToken ct) =>
        {
            if (!TryGetUserIdentity(principal, out var userId, out var email))
            {
                return Results.Unauthorized();
            }

            if (IsDemoEmail(email))
            {
                return Results.StatusCode(StatusCodes.Status403Forbidden);
            }

            var code = request.Code?.Trim() ?? string.Empty;
            var state = request.State?.Trim() ?? string.Empty;
            var redirectUri = request.RedirectUri?.Trim() ?? string.Empty;

            if (string.IsNullOrWhiteSpace(code) || string.IsNullOrWhiteSpace(state) || string.IsNullOrWhiteSpace(redirectUri))
            {
                return Results.BadRequest(new { message = "OAuth 回呼參數不完整。" });
            }

            var allowedUris = ResolveAllowedRedirectUris(options.Value, configuration, env);
            if (!allowedUris.Contains(redirectUri, StringComparer.Ordinal))
            {
                return Results.BadRequest(new { message = "Redirect URI 不在允許清單中。" });
            }

            if (!encryptionService.IsConfigured)
            {
                return Results.BadRequest(new { message = "Gmail Token 加密金鑰尚未設定。" });
            }

            var now = DateTimeOffset.UtcNow;
            var stateRecord = await db.OAuthStates
                .FirstOrDefaultAsync(s => s.State == state, ct);

            if (stateRecord is null
                || stateRecord.UserId != userId
                || stateRecord.UsedAt is not null
                || stateRecord.ExpiresAt <= now
                || !string.Equals(stateRecord.RedirectUri, redirectUri, StringComparison.Ordinal))
            {
                return Results.BadRequest(new { message = "OAuth state 驗證失敗或已過期，請重新連結 Gmail。" });
            }

            if (db.Database.IsRelational())
            {
                var updated = await db.OAuthStates
                    .Where(s => s.Id == stateRecord.Id && s.UsedAt == null && s.ExpiresAt > now)
                    .ExecuteUpdateAsync(setters => setters.SetProperty(s => s.UsedAt, now), ct);
                if (updated == 0)
                {
                    return Results.BadRequest(new { message = "OAuth state 已被使用或已過期，請重新連結 Gmail。" });
                }
            }
            else
            {
                stateRecord.UsedAt = now;
                await db.SaveChangesAsync(ct);
            }

            var exchangeResult = await googleOAuthClient.ExchangeCodeAsync(code, redirectUri, ct);
            if (!exchangeResult.Success || string.IsNullOrWhiteSpace(exchangeResult.RefreshToken))
            {
                return Results.BadRequest(new
                {
                    message = "未取得 Gmail refresh token，請重新連結並同意授權。",
                    errorCode = exchangeResult.ErrorCode ?? "missing_refresh_token",
                });
            }

            var encryptedRefreshToken = encryptionService.Encrypt(exchangeResult.RefreshToken, userId);
            DateTimeOffset? accessTokenExpiresAt = exchangeResult.ExpiresInSeconds is > 0
                ? now.AddSeconds(exchangeResult.ExpiresInSeconds.Value)
                : null;

            var existingToken = await db.GmailTokens.FirstOrDefaultAsync(t => t.UserId == userId, ct);
            if (existingToken is null)
            {
                existingToken = new GmailToken
                {
                    Id = Guid.NewGuid(),
                    UserId = userId,
                    EncryptedRefreshToken = encryptedRefreshToken,
                    AccessTokenExpiresAt = accessTokenExpiresAt,
                    UpdatedAt = now,
                    Status = "active",
                    LastScannedAt = null,
                    LastErrorCode = null,
                };
                db.GmailTokens.Add(existingToken);
            }
            else
            {
                existingToken.EncryptedRefreshToken = encryptedRefreshToken;
                existingToken.AccessTokenExpiresAt = accessTokenExpiresAt;
                existingToken.UpdatedAt = now;
                existingToken.Status = "active";
                existingToken.LastErrorCode = null;
            }

            await db.SaveChangesAsync(ct);

            return Results.Ok(new GmailStatusResponse(
                IsDemo: false,
                Connected: true,
                Status: existingToken.Status,
                LastScannedAt: existingToken.LastScannedAt,
                LastErrorCode: existingToken.LastErrorCode));
        });

        group.MapDelete("", async (
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            CancellationToken ct) =>
        {
            if (!TryGetUserIdentity(principal, out var userId, out var email))
            {
                return Results.Unauthorized();
            }

            if (IsDemoEmail(email))
            {
                return Results.StatusCode(StatusCodes.Status403Forbidden);
            }

            var existing = await db.GmailTokens.Where(t => t.UserId == userId).ToListAsync(ct);
            if (existing.Count > 0)
            {
                db.GmailTokens.RemoveRange(existing);
                await db.SaveChangesAsync(ct);
            }

            return Results.Ok(new GmailStatusResponse(
                IsDemo: false,
                Connected: false,
                Status: "disconnected",
                LastScannedAt: null,
                LastErrorCode: null));
        });

        return app;
    }

    private static bool TryGetUserIdentity(ClaimsPrincipal principal, out Guid userId, out string email)
    {
        var idClaim = principal.FindFirstValue(ClaimTypes.NameIdentifier);
        email = principal.FindFirstValue(ClaimTypes.Email)
            ?? principal.FindFirstValue("email")
            ?? string.Empty;
        return Guid.TryParse(idClaim, out userId) && !string.IsNullOrWhiteSpace(email);
    }

    private static bool IsDemoEmail(string email) =>
        string.Equals(email.Trim(), DemoAccountDefaults.Email, StringComparison.OrdinalIgnoreCase);

    private static string ResolveClientId(GmailOAuthOptions options, IConfiguration configuration) =>
        !string.IsNullOrWhiteSpace(options.ClientId)
            ? options.ClientId.Trim()
            : (configuration["GOOGLE_OAUTH_CLIENT_ID"] ?? Environment.GetEnvironmentVariable("GOOGLE_OAUTH_CLIENT_ID") ?? string.Empty).Trim();

    private static HashSet<string> ResolveAllowedRedirectUris(
        GmailOAuthOptions options,
        IConfiguration configuration,
        IHostEnvironment env)
    {
        var set = new HashSet<string>(StringComparer.Ordinal);
        foreach (var uri in options.AllowedRedirectUris)
        {
            if (!string.IsNullOrWhiteSpace(uri))
            {
                set.Add(uri.Trim());
            }
        }

        var rawEnv = configuration["GOOGLE_OAUTH_ALLOWED_REDIRECT_URIS"]
            ?? Environment.GetEnvironmentVariable("GOOGLE_OAUTH_ALLOWED_REDIRECT_URIS");
        if (!string.IsNullOrWhiteSpace(rawEnv))
        {
            foreach (var part in rawEnv.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
            {
                set.Add(part);
            }
        }

        if (set.Count == 0 && env.IsDevelopment())
        {
            set.Add("http://localhost:5173/auth/gmail/callback");
        }

        return set;
    }
}

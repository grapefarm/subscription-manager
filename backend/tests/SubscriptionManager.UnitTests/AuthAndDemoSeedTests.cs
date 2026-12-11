using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Identity;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;
using SubscriptionManager.Api.Contracts;
using SubscriptionManager.Core.Constants;
using SubscriptionManager.Infrastructure.Identity;
using SubscriptionManager.Infrastructure.Persistence;

namespace SubscriptionManager.UnitTests;

public sealed class TestWebApplicationFactory : WebApplicationFactory<Program>
{
    private readonly string _dbName = $"TestDb_{Guid.NewGuid():N}";

    protected override void ConfigureWebHost(IWebHostBuilder builder)
    {
        builder.UseSetting("Jwt:Secret", "test-only-signing-secret-key-at-least-32-bytes");
        builder.UseSetting("ConnectionStrings:DefaultConnection", "Host=localhost;Database=unused_in_tests");

        builder.ConfigureServices(services =>
        {
            services.RemoveAll<IDbContextOptionsConfiguration<ApplicationDbContext>>();
            services.RemoveAll<DbContextOptions<ApplicationDbContext>>();
            services.AddDbContext<ApplicationDbContext>(options =>
                options.UseInMemoryDatabase(_dbName));
        });
    }
}

public class AuthAndDemoSeedTests(TestWebApplicationFactory factory)
    : IClassFixture<TestWebApplicationFactory>
{
    [Fact]
    public async Task DemoAccount_LoginWithCredentials_ReturnsJwtAndFiveSeededSubscriptions()
    {
        var client = factory.CreateClient();

        var loginResponse = await client.PostAsJsonAsync(
            "/api/auth/login",
            new LoginRequest(DemoAccountDefaults.Email, DemoAccountDefaults.Password));

        Assert.Equal(HttpStatusCode.OK, loginResponse.StatusCode);

        var auth = await loginResponse.Content.ReadFromJsonAsync<AuthResponse>();
        Assert.NotNull(auth);
        Assert.False(string.IsNullOrWhiteSpace(auth.AccessToken));
        Assert.False(string.IsNullOrWhiteSpace(auth.RefreshToken));
        Assert.Equal(DemoAccountDefaults.Email, auth.User.Email);

        var lifetime = auth.ExpiresAt - DateTimeOffset.UtcNow;
        Assert.InRange(lifetime.TotalMinutes, 55, 61);

        client.DefaultRequestHeaders.Authorization =
            new AuthenticationHeaderValue("Bearer", auth.AccessToken);

        var subsResponse = await client.GetAsync("/api/subscriptions");
        Assert.Equal(HttpStatusCode.OK, subsResponse.StatusCode);

        var subscriptions = await subsResponse.Content.ReadFromJsonAsync<List<SubscriptionDto>>();
        Assert.NotNull(subscriptions);
        Assert.Equal(5, subscriptions.Count);

        var expectedNames = new[] { "Netflix", "Spotify", "YouTube", "iCloud+", "ChatGPT" };
        foreach (var name in expectedNames)
        {
            Assert.Contains(subscriptions, s => s.Name == name);
        }

        Assert.Contains(subscriptions, s => s.Name == "Netflix" && s.Amount == 390.00m);
        Assert.Contains(subscriptions, s => s.Name == "iCloud+" && s.Cycle == "yearly" && s.BillingMonth == 6);
    }

    [Fact]
    public async Task DemoSeeder_RunTwice_DoesNotDuplicateSubscriptions()
    {
        using var scope = factory.Services.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
        var userManager = scope.ServiceProvider.GetRequiredService<UserManager<ApplicationUser>>();

        await DemoDataSeeder.SeedAsync(db, userManager);
        await DemoDataSeeder.SeedAsync(db, userManager);

        var demoUser = await userManager.FindByEmailAsync(DemoAccountDefaults.Email);
        Assert.NotNull(demoUser);

        var count = await db.Subscriptions.CountAsync(s => s.UserId == demoUser.Id && !s.IsDeleted);
        Assert.Equal(5, count);
    }

    [Fact]
    public async Task AuthEndpoints_NullOrBlankEmail_ReturnsBadRequest()
    {
        var client = factory.CreateClient();

        var registerResponse = await client.PostAsJsonAsync(
            "/api/auth/register",
            new { email = (string?)null, password = "Password123" });
        Assert.Equal(HttpStatusCode.BadRequest, registerResponse.StatusCode);

        var loginResponse = await client.PostAsJsonAsync(
            "/api/auth/login",
            new { email = (string?)null, password = "Password123" });
        Assert.Equal(HttpStatusCode.BadRequest, loginResponse.StatusCode);
    }

    [Fact]
    public async Task RefreshToken_RotatesAndRejectsReusedToken()
    {
        var client = factory.CreateClient();

        var demoResponse = await client.PostAsync("/api/auth/demo", null);
        Assert.Equal(HttpStatusCode.OK, demoResponse.StatusCode);
        var auth = await demoResponse.Content.ReadFromJsonAsync<AuthResponse>();
        Assert.NotNull(auth);

        var refreshResponse = await client.PostAsJsonAsync(
            "/api/auth/refresh",
            new RefreshRequest(auth.RefreshToken));
        Assert.Equal(HttpStatusCode.OK, refreshResponse.StatusCode);

        var rotated = await refreshResponse.Content.ReadFromJsonAsync<AuthResponse>();
        Assert.NotNull(rotated);
        Assert.NotEqual(auth.RefreshToken, rotated.RefreshToken);

        var reuseResponse = await client.PostAsJsonAsync(
            "/api/auth/refresh",
            new RefreshRequest(auth.RefreshToken));
        Assert.Equal(HttpStatusCode.Unauthorized, reuseResponse.StatusCode);
    }

    [Fact]
    public async Task SubscriptionsEndpoint_WithoutToken_ReturnsUnauthorized()
    {
        var client = factory.CreateClient();

        var response = await client.GetAsync("/api/subscriptions");

        Assert.Equal(HttpStatusCode.Unauthorized, response.StatusCode);
    }
}

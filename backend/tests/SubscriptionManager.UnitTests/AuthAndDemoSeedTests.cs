using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using Microsoft.AspNetCore.Mvc.Testing;
using SubscriptionManager.Api.Contracts;
using SubscriptionManager.Core.Constants;

namespace SubscriptionManager.UnitTests;

public class AuthAndDemoSeedTests(WebApplicationFactory<Program> factory)
    : IClassFixture<WebApplicationFactory<Program>>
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
        Assert.Contains(subscriptions, s => s.Name == "Netflix" && s.Amount == 390.00m);
        Assert.Contains(subscriptions, s => s.Name == "iCloud+" && s.Cycle == "yearly" && s.BillingMonth == 6);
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

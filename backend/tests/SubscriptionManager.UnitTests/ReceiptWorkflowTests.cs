using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using SubscriptionManager.Api.Contracts;

namespace SubscriptionManager.UnitTests;

public class ReceiptWorkflowTests(TestWebApplicationFactory factory)
    : IClassFixture<TestWebApplicationFactory>
{
    private async Task<HttpClient> CreateRegisteredClientAsync()
    {
        var client = factory.CreateClient();
        var email = $"user_{Guid.NewGuid():N}@subman.app";

        var registerResponse = await client.PostAsJsonAsync(
            "/api/auth/register",
            new RegisterRequest(email, "Password123"));

        Assert.Equal(HttpStatusCode.Created, registerResponse.StatusCode);
        var auth = await registerResponse.Content.ReadFromJsonAsync<AuthResponse>();
        Assert.NotNull(auth);

        client.DefaultRequestHeaders.Authorization =
            new AuthenticationHeaderValue("Bearer", auth.AccessToken);
        return client;
    }

    [Fact]
    public async Task SamplePendingReceipt_ConfirmWritesSubscriptionAndUpdatesSummary()
    {
        var client = await CreateRegisteredClientAsync();

        var sampleResponse = await client.PostAsync("/api/receipts/sample", null);
        Assert.Equal(HttpStatusCode.Created, sampleResponse.StatusCode);
        var sample = await sampleResponse.Content.ReadFromJsonAsync<ParsedReceiptDto>();
        Assert.NotNull(sample);
        Assert.Equal("pending", sample.Status);

        var pending = await client.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts?status=pending");
        Assert.NotNull(pending);
        Assert.Single(pending);

        var confirmResponse = await client.PostAsJsonAsync(
            $"/api/receipts/{sample.Id}/confirm",
            new ConfirmReceiptRequest("音樂", "monthly"));
        Assert.Equal(HttpStatusCode.OK, confirmResponse.StatusCode);
        var confirmed = await confirmResponse.Content.ReadFromJsonAsync<ConfirmReceiptResponse>();
        Assert.NotNull(confirmed);
        Assert.Equal("confirmed", confirmed.Receipt.Status);
        Assert.Equal("Spotify Duo", confirmed.Subscription.Name);
        Assert.Equal(198.00m, confirmed.Subscription.Amount);

        var pendingAfter = await client.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts?status=pending");
        Assert.NotNull(pendingAfter);
        Assert.Empty(pendingAfter);

        var summary = await client.GetFromJsonAsync<SubscriptionSummaryDto>("/api/subscriptions/summary");
        Assert.NotNull(summary);
        Assert.Equal(198.00m, summary.MonthlyTotal);
    }

    [Fact]
    public async Task DismissReceipt_MarksDismissedWithoutCreatingSubscription()
    {
        var client = await CreateRegisteredClientAsync();

        var sampleResponse = await client.PostAsync("/api/receipts/sample", null);
        var sample = await sampleResponse.Content.ReadFromJsonAsync<ParsedReceiptDto>();
        Assert.NotNull(sample);

        var dismissResponse = await client.PostAsync($"/api/receipts/{sample.Id}/dismiss", null);
        Assert.Equal(HttpStatusCode.OK, dismissResponse.StatusCode);
        var dismissed = await dismissResponse.Content.ReadFromJsonAsync<ParsedReceiptDto>();
        Assert.NotNull(dismissed);
        Assert.Equal("dismissed", dismissed.Status);

        var subs = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(subs);
        Assert.Empty(subs);
    }

    [Fact]
    public async Task ReceiptEndpoints_EnforceUserIsolation()
    {
        var clientA = await CreateRegisteredClientAsync();
        var clientB = await CreateRegisteredClientAsync();

        var sampleResponse = await clientA.PostAsync("/api/receipts/sample", null);
        var sample = await sampleResponse.Content.ReadFromJsonAsync<ParsedReceiptDto>();
        Assert.NotNull(sample);

        Assert.Equal(HttpStatusCode.NotFound, (await clientB.PostAsJsonAsync($"/api/receipts/{sample.Id}/confirm", new ConfirmReceiptRequest())).StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await clientB.PostAsync($"/api/receipts/{sample.Id}/dismiss", null)).StatusCode);

        var bPending = await clientB.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts?status=pending");
        Assert.NotNull(bPending);
        Assert.Empty(bPending);
    }
}

using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging.Abstractions;
using SubscriptionManager.Api.Contracts;
using SubscriptionManager.Api.Services;
using SubscriptionManager.Core.Services;

namespace SubscriptionManager.UnitTests;

public class ExportImportAndRemindersTests(TestWebApplicationFactory factory)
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
    public async Task ExportAndImport_RestoresSubscriptionsInAnotherAccount_AndSkipsDuplicates()
    {
        var clientA = await CreateRegisteredClientAsync();
        var clientB = await CreateRegisteredClientAsync();

        await clientA.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("Netflix", 390m, "TWD", "monthly", 15, null, "影音", 3, new DateOnly(2026, 6, 1), "家庭方案"));

        var createCancelled = await clientA.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("iCloud+", 300m, "TWD", "yearly", 10, 6, "雲端", 3, new DateOnly(2025, 6, 1), null));
        var createdItem = await createCancelled.Content.ReadFromJsonAsync<SubscriptionDto>();
        Assert.NotNull(createdItem);
        await clientA.PostAsync($"/api/subscriptions/{createdItem.Id}/cancel", null);

        var exported = await clientA.GetFromJsonAsync<SubscriptionExportDto>("/api/subscriptions/export");
        Assert.NotNull(exported);
        Assert.Equal(2, exported.Subscriptions.Count);

        var importResponse = await clientB.PostAsJsonAsync(
            "/api/subscriptions/import",
            new ImportSubscriptionsRequest(exported.Subscriptions));
        Assert.Equal(HttpStatusCode.OK, importResponse.StatusCode);

        var importResult = await importResponse.Content.ReadFromJsonAsync<ImportSubscriptionsResultDto>();
        Assert.NotNull(importResult);
        Assert.Equal(2, importResult.ImportedCount);
        Assert.Equal(0, importResult.SkippedCount);

        var bList = await clientB.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(bList);
        Assert.Equal(2, bList.Count);
        Assert.Contains(bList, s => s.Name == "Netflix" && s.Status == "active");
        Assert.Contains(bList, s => s.Name == "iCloud+" && s.Status == "cancelled" && s.BillingMonth == 6);

        var duplicateImport = await clientB.PostAsJsonAsync(
            "/api/subscriptions/import",
            new ImportSubscriptionsRequest(exported.Subscriptions));
        var dupResult = await duplicateImport.Content.ReadFromJsonAsync<ImportSubscriptionsResultDto>();
        Assert.NotNull(dupResult);
        Assert.Equal(0, dupResult.ImportedCount);
        Assert.Equal(2, dupResult.SkippedCount);
    }

    [Fact]
    public async Task Import_InvalidItem_ReturnsBadRequestWithoutPartialInsert()
    {
        var client = await CreateRegisteredClientAsync();

        var invalidImport = new ImportSubscriptionsRequest([
            new ExportedSubscriptionDto("Netflix", 390m, "TWD", "monthly", 15, null, "影音", "active", 3, new DateOnly(2026, 6, 1), null, null),
            new ExportedSubscriptionDto("Bad", 100m, "TWD", "5", 10, null, "工具", "active", 3, new DateOnly(2026, 6, 1), null, null)
        ]);

        var response = await client.PostAsJsonAsync("/api/subscriptions/import", invalidImport);
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);

        var list = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(list);
        Assert.Empty(list);
    }

    [Fact]
    public async Task Import_NullItemInList_ReturnsBadRequest()
    {
        var client = await CreateRegisteredClientAsync();

        var response = await client.PostAsJsonAsync(
            "/api/subscriptions/import",
            new { subscriptions = new object?[] { null } });

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Import_StartDateYear9999_ReturnsBadRequest()
    {
        var client = await CreateRegisteredClientAsync();

        var invalidImport = new ImportSubscriptionsRequest([
            new ExportedSubscriptionDto("Netflix", 390m, "TWD", "monthly", 15, null, "影音", "active", 3, new DateOnly(9999, 12, 31), null, null)
        ]);

        var response = await client.PostAsJsonAsync("/api/subscriptions/import", invalidImport);
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);

        var list = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(list);
        Assert.Empty(list);
    }

    [Fact]
    public async Task RemindersEndpoint_ReturnsOnlyActiveDueSoonSubscriptions()
    {
        var client = await CreateRegisteredClientAsync();
        var today = SubscriptionCalculator.GetTaipeiToday();
        var dueInTwoDays = today.AddDays(2);
        var dueInTenDays = today.AddDays(10);

        await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("DueSoonApp", 199m, "TWD", "monthly", dueInTwoDays.Day, null, "工具", 3, today));

        await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("LaterApp", 299m, "TWD", "monthly", dueInTenDays.Day, null, "工具", 3, today));

        var cancelledDueSoon = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("CancelledApp", 99m, "TWD", "monthly", dueInTwoDays.Day, null, "工具", 3, today));
        var cancelledDto = await cancelledDueSoon.Content.ReadFromJsonAsync<SubscriptionDto>();
        Assert.NotNull(cancelledDto);
        await client.PostAsync($"/api/subscriptions/{cancelledDto.Id}/cancel", null);

        var reminders = await client.GetFromJsonAsync<List<ReminderItemDto>>("/api/subscriptions/reminders");
        Assert.NotNull(reminders);
        Assert.Single(reminders);
        Assert.Equal("DueSoonApp", reminders[0].Name);
        Assert.InRange(reminders[0].DaysUntilBilling, 0, 3);
    }

    [Fact]
    public async Task UpcomingBillingReminderService_CheckAndNotifyAsync_RunsWithoutError()
    {
        var scopeFactory = factory.Services.GetRequiredService<IServiceScopeFactory>();
        var service = new UpcomingBillingReminderService(
            scopeFactory,
            NullLogger<UpcomingBillingReminderService>.Instance);

        var count = await service.CheckAndNotifyAsync(SubscriptionCalculator.GetTaipeiToday());
        Assert.True(count >= 0);
    }
}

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
    public async Task ExportAndImport_RestoresAllItemsWithoutDedup_AndPreservesCreatedAt()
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
        Assert.All(exported.Subscriptions, s => Assert.NotNull(s.CreatedAt));

        var historicalCreatedAt = new DateTimeOffset(2026, 10, 15, 8, 0, 0, TimeSpan.FromHours(8));
        var historicalPayload = exported.Subscriptions
            .Select(s => s with { CreatedAt = historicalCreatedAt, UpdatedAt = historicalCreatedAt })
            .ToList();

        var importResponse = await clientB.PostAsJsonAsync(
            "/api/subscriptions/import",
            new ImportSubscriptionsRequest(historicalPayload));
        Assert.Equal(HttpStatusCode.OK, importResponse.StatusCode);

        var importResult = await importResponse.Content.ReadFromJsonAsync<ImportSubscriptionsResultDto>();
        Assert.NotNull(importResult);
        Assert.Equal(2, importResult.ImportedCount);
        Assert.Equal(0, importResult.SkippedCount);

        var reExported = await clientB.GetFromJsonAsync<SubscriptionExportDto>("/api/subscriptions/export");
        Assert.NotNull(reExported);
        Assert.Equal(2, reExported.Subscriptions.Count);
        Assert.All(reExported.Subscriptions, s => Assert.Equal(historicalCreatedAt, s.CreatedAt));

        var duplicateImport = await clientB.PostAsJsonAsync(
            "/api/subscriptions/import",
            new ImportSubscriptionsRequest(historicalPayload));
        var dupResult = await duplicateImport.Content.ReadFromJsonAsync<ImportSubscriptionsResultDto>();
        Assert.NotNull(dupResult);
        Assert.Equal(2, dupResult.ImportedCount);
        Assert.Equal(4, dupResult.TotalCount);
    }

    [Fact]
    public async Task Import_InvalidItemOrBoundaryStartDate_ReturnsBadRequestWithoutPartialInsert()
    {
        var client = await CreateRegisteredClientAsync();

        var invalidImport = new ImportSubscriptionsRequest([
            new ExportedSubscriptionDto("Netflix", 390m, "TWD", "monthly", 15, null, "影音", "active", 3, new DateOnly(2026, 6, 1), null, null),
            new ExportedSubscriptionDto("Bad", 100m, "TWD", "5", 10, null, "工具", "active", 3, new DateOnly(2026, 6, 1), null, null)
        ]);

        var response = await client.PostAsJsonAsync("/api/subscriptions/import", invalidImport);
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);

        var nullResponse = await client.PostAsJsonAsync(
            "/api/subscriptions/import",
            new { subscriptions = new object?[] { null } });
        Assert.Equal(HttpStatusCode.BadRequest, nullResponse.StatusCode);

        var minDateResponse = await client.PostAsJsonAsync(
            "/api/subscriptions/import",
            new ImportSubscriptionsRequest([
                new ExportedSubscriptionDto("Netflix", 390m, "TWD", "monthly", 15, null, "影音", "active", 3, new DateOnly(1, 1, 1), null, null)
            ]));
        Assert.Equal(HttpStatusCode.BadRequest, minDateResponse.StatusCode);

        var maxDateResponse = await client.PostAsJsonAsync(
            "/api/subscriptions/import",
            new ImportSubscriptionsRequest([
                new ExportedSubscriptionDto("Netflix", 390m, "TWD", "monthly", 15, null, "影音", "active", 3, new DateOnly(9999, 12, 31), null, null)
            ]));
        Assert.Equal(HttpStatusCode.BadRequest, maxDateResponse.StatusCode);

        var maxCreatedAtResponse = await client.PostAsJsonAsync(
            "/api/subscriptions/import",
            new ImportSubscriptionsRequest([
                new ExportedSubscriptionDto("Netflix", 390m, "TWD", "monthly", 15, null, "影音", "active", 3, new DateOnly(2026, 6, 1), null, null, new DateTimeOffset(9999, 12, 31, 0, 0, 0, TimeSpan.Zero))
            ]));
        Assert.Equal(HttpStatusCode.BadRequest, maxCreatedAtResponse.StatusCode);

        var minCreatedAtResponse = await client.PostAsJsonAsync(
            "/api/subscriptions/import",
            new ImportSubscriptionsRequest([
                new ExportedSubscriptionDto("Netflix", 390m, "TWD", "monthly", 15, null, "影音", "active", 3, new DateOnly(2026, 6, 1), null, null, new DateTimeOffset(1, 1, 1, 0, 0, 0, TimeSpan.Zero))
            ]));
        Assert.Equal(HttpStatusCode.BadRequest, minCreatedAtResponse.StatusCode);

        var badUpdatedAtResponse = await client.PostAsJsonAsync(
            "/api/subscriptions/import",
            new ImportSubscriptionsRequest([
                new ExportedSubscriptionDto("Netflix", 390m, "TWD", "monthly", 15, null, "影音", "active", 3, new DateOnly(2026, 6, 1), null, null, new DateTimeOffset(2026, 6, 1, 0, 0, 0, TimeSpan.Zero), new DateTimeOffset(9999, 12, 31, 0, 0, 0, TimeSpan.Zero))
            ]));
        Assert.Equal(HttpStatusCode.BadRequest, badUpdatedAtResponse.StatusCode);
        var badUpdatedAtBody = await badUpdatedAtResponse.Content.ReadAsStringAsync();
        Assert.Contains("更新時間", badUpdatedAtBody);

        var updatedBeforeCreatedResponse = await client.PostAsJsonAsync(
            "/api/subscriptions/import",
            new ImportSubscriptionsRequest([
                new ExportedSubscriptionDto("Netflix", 390m, "TWD", "monthly", 15, null, "影音", "active", 3, new DateOnly(2026, 6, 1), null, null, new DateTimeOffset(2026, 6, 2, 0, 0, 0, TimeSpan.Zero), new DateTimeOffset(2026, 6, 1, 0, 0, 0, TimeSpan.Zero))
            ]));
        Assert.Equal(HttpStatusCode.BadRequest, updatedBeforeCreatedResponse.StatusCode);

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
    public async Task UpcomingBillingReminderService_RecordsSentAndDoesNotDuplicateSameBillingDate()
    {
        var client = await CreateRegisteredClientAsync();
        var today = SubscriptionCalculator.GetTaipeiToday();
        var dueInOneDay = today.AddDays(1);

        await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("NotifyOnceApp", 199m, "TWD", "monthly", dueInOneDay.Day, null, "工具", 3, today));

        var scopeFactory = factory.Services.GetRequiredService<IServiceScopeFactory>();
        var service = new UpcomingBillingReminderService(
            scopeFactory,
            NullLogger<UpcomingBillingReminderService>.Instance);

        var firstRun = await service.CheckAndNotifyAsync(today);
        Assert.True(firstRun >= 1);

        var secondRun = await service.CheckAndNotifyAsync(today);
        Assert.Equal(0, secondRun);
    }
}

using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using Microsoft.AspNetCore.Identity;
using Microsoft.Extensions.DependencyInjection;
using SubscriptionManager.Api.Contracts;
using SubscriptionManager.Core.Constants;
using SubscriptionManager.Infrastructure.Identity;
using SubscriptionManager.Infrastructure.Persistence;

namespace SubscriptionManager.UnitTests;

public class SubscriptionCrudTests(TestWebApplicationFactory factory)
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
    public async Task CreateUpdateCancelReactivateCheckInDelete_UpdatesSummaryAndStatus()
    {
        var client = await CreateRegisteredClientAsync();

        var createResponse = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest(
                Name: "Netflix",
                Amount: 390.00m,
                Currency: "TWD",
                Cycle: "monthly",
                BillingDay: 15,
                BillingMonth: null,
                Category: "影音",
                RemindBeforeDays: 3,
                StartDate: new DateOnly(2026, 1, 15)));

        Assert.Equal(HttpStatusCode.Created, createResponse.StatusCode);
        var created = await createResponse.Content.ReadFromJsonAsync<SubscriptionDto>();
        Assert.NotNull(created);
        Assert.Equal(390.00m, created.MonthlyAverage);
        Assert.Equal(4680.00m, created.YearlySavings);

        var summary1 = await client.GetFromJsonAsync<SubscriptionSummaryDto>("/api/subscriptions/summary");
        Assert.NotNull(summary1);
        Assert.Equal(390.00m, summary1.MonthlyTotal);
        Assert.Equal(1, summary1.ActiveCount);

        var updateResponse = await client.PutAsJsonAsync(
            $"/api/subscriptions/{created.Id}",
            new UpdateSubscriptionRequest(
                Name: "Netflix Premium",
                Amount: 460.00m,
                Currency: "TWD",
                Cycle: "monthly",
                BillingDay: 31,
                BillingMonth: null,
                Category: "影音",
                RemindBeforeDays: 5));

        Assert.Equal(HttpStatusCode.OK, updateResponse.StatusCode);

        var checkInResponse = await client.PostAsync($"/api/subscriptions/{created.Id}/check-in", null);
        Assert.Equal(HttpStatusCode.OK, checkInResponse.StatusCode);
        var detail = await checkInResponse.Content.ReadFromJsonAsync<SubscriptionDetailDto>();
        Assert.NotNull(detail);
        Assert.Equal(0, detail.DaysSinceLastUsed);

        var cancelResponse = await client.PostAsync($"/api/subscriptions/{created.Id}/cancel", null);
        Assert.Equal(HttpStatusCode.OK, cancelResponse.StatusCode);

        var summaryAfterCancel = await client.GetFromJsonAsync<SubscriptionSummaryDto>("/api/subscriptions/summary");
        Assert.NotNull(summaryAfterCancel);
        Assert.Equal(0.00m, summaryAfterCancel.MonthlyTotal);
        Assert.Equal(0, summaryAfterCancel.ActiveCount);

        var reactivateResponse = await client.PostAsync($"/api/subscriptions/{created.Id}/reactivate", null);
        Assert.Equal(HttpStatusCode.OK, reactivateResponse.StatusCode);

        var summaryAfterReactivate = await client.GetFromJsonAsync<SubscriptionSummaryDto>("/api/subscriptions/summary");
        Assert.NotNull(summaryAfterReactivate);
        Assert.Equal(460.00m, summaryAfterReactivate.MonthlyTotal);
        Assert.Equal(1, summaryAfterReactivate.ActiveCount);

        var deleteResponse = await client.DeleteAsync($"/api/subscriptions/{created.Id}");
        Assert.Equal(HttpStatusCode.NoContent, deleteResponse.StatusCode);

        var listAfterDelete = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(listAfterDelete);
        Assert.Empty(listAfterDelete);
    }

    [Fact]
    public async Task CreateSubscription_InvalidPayload_ReturnsBadRequest()
    {
        var client = await CreateRegisteredClientAsync();

        var invalidAmount = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("Test", 0m, "TWD", "monthly", 10, null, "工具", 3, null));
        Assert.Equal(HttpStatusCode.BadRequest, invalidAmount.StatusCode);

        var missingBillingMonth = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("iCloud+", 300m, "TWD", "yearly", 10, null, "雲端", 3, null));
        Assert.Equal(HttpStatusCode.BadRequest, missingBillingMonth.StatusCode);
    }

    [Theory]
    [InlineData("5")]
    [InlineData("1")]
    [InlineData("Monthly, Yearly")]
    public async Task CreateSubscription_NumericOrCompositeCycle_ReturnsBadRequestWithoutCorruptingAccount(string invalidCycle)
    {
        var client = await CreateRegisteredClientAsync();

        var response = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("Netflix", 390m, "TWD", invalidCycle, 15, null, "影音", 3, null));

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);

        var listResponse = await client.GetAsync("/api/subscriptions");
        Assert.Equal(HttpStatusCode.OK, listResponse.StatusCode);
        var items = await listResponse.Content.ReadFromJsonAsync<List<SubscriptionDto>>();
        Assert.NotNull(items);
        Assert.Empty(items);

        var summaryResponse = await client.GetAsync("/api/subscriptions/summary");
        Assert.Equal(HttpStatusCode.OK, summaryResponse.StatusCode);
    }

    [Fact]
    public async Task CreateSubscription_ExceedingLengthOrPrecisionLimits_ReturnsBadRequest()
    {
        var client = await CreateRegisteredClientAsync();

        var oversizedAmount = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("Netflix", 100_000_000_000_000_000m, "TWD", "monthly", 15, null, "影音", 3, null));
        Assert.Equal(HttpStatusCode.BadRequest, oversizedAmount.StatusCode);

        var longName = new string('A', 200);
        var oversizedName = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest(longName, 390m, "TWD", "monthly", 15, null, "影音", 3, null));
        Assert.Equal(HttpStatusCode.BadRequest, oversizedName.StatusCode);

        var invalidCurrency = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("Netflix", 390m, "TOOLONGCUR", "monthly", 15, null, "影音", 3, null));
        Assert.Equal(HttpStatusCode.BadRequest, invalidCurrency.StatusCode);

        var longNotes = new string('B', 201);
        var oversizedNotes = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("Netflix", 390m, "TWD", "monthly", 15, null, "影音", 3, null, longNotes));
        Assert.Equal(HttpStatusCode.BadRequest, oversizedNotes.StatusCode);

        var outOfRangeStartDate = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("Netflix", 390m, "TWD", "monthly", 15, null, "影音", 3, new DateOnly(9999, 12, 31)));
        Assert.Equal(HttpStatusCode.BadRequest, outOfRangeStartDate.StatusCode);
    }

    [Fact]
    public async Task CreateAndUpdateSubscription_WithNotes_ReturnsNotesInDetail()
    {
        var client = await CreateRegisteredClientAsync();

        var createResponse = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("Netflix", 390m, "TWD", "monthly", 15, null, "影音", 3, null, "  家庭方案分帳  "));
        Assert.Equal(HttpStatusCode.Created, createResponse.StatusCode);
        var created = await createResponse.Content.ReadFromJsonAsync<SubscriptionDto>();
        Assert.NotNull(created);

        var detail = await client.GetFromJsonAsync<SubscriptionDetailDto>($"/api/subscriptions/{created.Id}");
        Assert.NotNull(detail);
        Assert.Equal("家庭方案分帳", detail.Notes);

        var oversizedUpdateNotes = await client.PutAsJsonAsync(
            $"/api/subscriptions/{created.Id}",
            new UpdateSubscriptionRequest("Netflix", 390m, "TWD", "monthly", 15, null, "影音", 3, new string('C', 201)));
        Assert.Equal(HttpStatusCode.BadRequest, oversizedUpdateNotes.StatusCode);
    }

    [Fact]
    public async Task UserIsolation_OtherUserCannotReadOrMutateOwnersSubscription()
    {
        var clientA = await CreateRegisteredClientAsync();
        var clientB = await CreateRegisteredClientAsync();

        var createResponse = await clientA.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("Netflix", 390m, "TWD", "monthly", 15, null, "影音", 3, null));
        Assert.Equal(HttpStatusCode.Created, createResponse.StatusCode);
        var created = await createResponse.Content.ReadFromJsonAsync<SubscriptionDto>();
        Assert.NotNull(created);

        Assert.Equal(HttpStatusCode.NotFound, (await clientB.GetAsync($"/api/subscriptions/{created.Id}")).StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await clientB.PutAsJsonAsync(
            $"/api/subscriptions/{created.Id}",
            new UpdateSubscriptionRequest("Hacked", 1m, "TWD", "monthly", 1, null, "其他", 3))).StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await clientB.PostAsync($"/api/subscriptions/{created.Id}/cancel", null)).StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await clientB.PostAsync($"/api/subscriptions/{created.Id}/reactivate", null)).StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await clientB.PostAsync($"/api/subscriptions/{created.Id}/check-in", null)).StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await clientB.DeleteAsync($"/api/subscriptions/{created.Id}")).StatusCode);

        var bList = await clientB.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(bList);
        Assert.Empty(bList);

        var aItem = await clientA.GetFromJsonAsync<SubscriptionDetailDto>($"/api/subscriptions/{created.Id}");
        Assert.NotNull(aItem);
        Assert.Equal("Netflix", aItem.Name);
        Assert.Equal("active", aItem.Status);
    }

    [Fact]
    public async Task DemoAccount_ResetsDaily_RestoringFiveDefaultSubscriptions()
    {
        var client = factory.CreateClient();
        var demoAuthResponse = await client.PostAsync("/api/auth/demo", null);
        Assert.Equal(HttpStatusCode.OK, demoAuthResponse.StatusCode);
        var auth = await demoAuthResponse.Content.ReadFromJsonAsync<AuthResponse>();
        Assert.NotNull(auth);

        client.DefaultRequestHeaders.Authorization =
            new AuthenticationHeaderValue("Bearer", auth.AccessToken);

        var createExtra = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("Temporary App", 120m, "TWD", "monthly", 5, null, "工具", 3, null));
        Assert.Equal(HttpStatusCode.Created, createExtra.StatusCode);

        using (var scope = factory.Services.CreateScope())
        {
            var userManager = scope.ServiceProvider.GetRequiredService<UserManager<ApplicationUser>>();
            var demoUser = await userManager.FindByEmailAsync(DemoAccountDefaults.Email);
            Assert.NotNull(demoUser);
            demoUser.LastDemoResetDate = DemoDataSeeder.GetTaipeiToday().AddDays(-1);
            await userManager.UpdateAsync(demoUser);
        }

        var resetList = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(resetList);
        Assert.Equal(5, resetList.Count);
        Assert.DoesNotContain(resetList, s => s.Name == "Temporary App");
    }

    [Fact]
    public async Task DemoSummary_ReturnsExpectedCategoryTotalsAndSingleMonthSeries()
    {
        var client = factory.CreateClient();
        var demoAuthResponse = await client.PostAsync("/api/auth/demo", null);
        Assert.Equal(HttpStatusCode.OK, demoAuthResponse.StatusCode);
        var auth = await demoAuthResponse.Content.ReadFromJsonAsync<AuthResponse>();
        Assert.NotNull(auth);

        client.DefaultRequestHeaders.Authorization =
            new AuthenticationHeaderValue("Bearer", auth.AccessToken);

        var summary = await client.GetFromJsonAsync<SubscriptionSummaryDto>("/api/subscriptions/summary");
        Assert.NotNull(summary);
        Assert.Equal(1413.00m, summary.MonthlyTotal);
        Assert.Equal(5, summary.ActiveCount);
        Assert.True(summary.HasMixedCycles);
        Assert.Single(summary.MonthlySeries);
        Assert.Equal(1413.00m, summary.MonthlySeries[0].MonthlyAverage);
        Assert.Null(summary.MonthOverMonthDelta);

        Assert.Contains(summary.CategoryTotals, c => c.Category == "工具" && c.MonthlyAverage == 650.00m && c.Percentage == 46.0m);
        Assert.Contains(summary.CategoryTotals, c => c.Category == "影音" && c.MonthlyAverage == 589.00m && c.Percentage == 41.7m);
        Assert.Contains(summary.CategoryTotals, c => c.Category == "音樂" && c.MonthlyAverage == 149.00m && c.Percentage == 10.5m);
        Assert.Contains(summary.CategoryTotals, c => c.Category == "雲端" && c.MonthlyAverage == 25.00m && c.Percentage == 1.8m);
    }

    [Fact]
    public async Task SubscriptionColor_CreateUpdateRejectInvalidAndExportImport()
    {
        var client = await CreateRegisteredClientAsync();

        // Create with valid color "amber"
        var createResp = await client.PostAsJsonAsync("/api/subscriptions", new CreateSubscriptionRequest(
            "Grok Premium", 1090m, "TWD", "monthly", 30, null, "工具", 3, null, null, "amber"));
        Assert.Equal(HttpStatusCode.Created, createResp.StatusCode);
        var created = await createResp.Content.ReadFromJsonAsync<SubscriptionDto>();
        Assert.NotNull(created);
        Assert.Equal("amber", created.Color);

        // Reject invalid color
        var badResp = await client.PostAsJsonAsync("/api/subscriptions", new CreateSubscriptionRequest(
            "Bad Color", 100m, "TWD", "monthly", 1, null, "其他", 3, null, null, "neon-pink"));
        Assert.Equal(HttpStatusCode.BadRequest, badResp.StatusCode);

        // Update color to "sky"
        var updateResp = await client.PutAsJsonAsync($"/api/subscriptions/{created.Id}", new UpdateSubscriptionRequest(
            "Grok Premium", 1090m, "TWD", "monthly", 30, null, "工具", 3, null, "sky"));
        Assert.Equal(HttpStatusCode.OK, updateResp.StatusCode);
        var updated = await updateResp.Content.ReadFromJsonAsync<SubscriptionDto>();
        Assert.NotNull(updated);
        Assert.Equal("sky", updated.Color);

        // Detail endpoint includes color
        var detail = await client.GetFromJsonAsync<SubscriptionDetailDto>($"/api/subscriptions/{created.Id}");
        Assert.NotNull(detail);
        Assert.Equal("sky", detail.Color);

        // Export & import preserves color
        var exported = await client.GetFromJsonAsync<SubscriptionExportDto>("/api/subscriptions/export");
        Assert.NotNull(exported);
        Assert.Contains(exported.Subscriptions, s => s.Name == "Grok Premium" && s.Color == "sky");

        // Import into a second user
        var client2 = await CreateRegisteredClientAsync();
        var importResp = await client2.PostAsJsonAsync("/api/subscriptions/import", new ImportSubscriptionsRequest(exported.Subscriptions));
        Assert.Equal(HttpStatusCode.OK, importResp.StatusCode);
        var importedList = await client2.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(importedList);
        Assert.Contains(importedList, s => s.Name == "Grok Premium" && s.Color == "sky");
    }
}

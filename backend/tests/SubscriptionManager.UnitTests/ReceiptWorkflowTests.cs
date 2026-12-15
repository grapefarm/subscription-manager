using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using Microsoft.AspNetCore.Identity;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using SubscriptionManager.Api.Contracts;
using SubscriptionManager.Core.Constants;
using SubscriptionManager.Core.Entities;
using SubscriptionManager.Infrastructure.Identity;
using SubscriptionManager.Infrastructure.Persistence;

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

    [Fact]
    public async Task ConfirmReceipt_InvalidData_ReturnsBadRequestAndLeavesReceiptPending()
    {
        var client = await CreateRegisteredClientAsync();
        var me = await client.GetFromJsonAsync<AuthUserDto>("/api/auth/me");
        Assert.NotNull(me);

        Guid badAmountId;
        Guid badDateId;
        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            var r1 = new ParsedReceipt
            {
                UserId = me.Id,
                Provider = "netflix",
                ItemName = "Netflix",
                Amount = -100m,
                Currency = "TWD",
                BillingDate = new DateOnly(2026, 12, 14),
                GmailMessageId = $"bad-amt-{Guid.NewGuid():N}",
                RawSnippet = "bad",
                Cycle = SubscriptionCycle.Monthly,
                Category = "影音",
                Status = ParsedReceiptStatus.Pending
            };
            var r2 = new ParsedReceipt
            {
                UserId = me.Id,
                Provider = "netflix",
                ItemName = "Netflix",
                Amount = 390m,
                Currency = "TWD",
                BillingDate = new DateOnly(9999, 12, 31),
                GmailMessageId = $"bad-date-{Guid.NewGuid():N}",
                RawSnippet = "bad date",
                Cycle = SubscriptionCycle.Monthly,
                Category = "影音",
                Status = ParsedReceiptStatus.Pending
            };
            db.ParsedReceipts.AddRange(r1, r2);
            await db.SaveChangesAsync();
            badAmountId = r1.Id;
            badDateId = r2.Id;
        }

        Assert.Equal(HttpStatusCode.BadRequest, (await client.PostAsJsonAsync($"/api/receipts/{badAmountId}/confirm", new ConfirmReceiptRequest())).StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, (await client.PostAsJsonAsync($"/api/receipts/{badDateId}/confirm", new ConfirmReceiptRequest())).StatusCode);

        var subs = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(subs);
        Assert.Empty(subs);
    }

    [Fact]
    public async Task ConfirmReceipt_ConcurrentRequests_OnlyOneSucceedsOthersReturnConflict()
    {
        var client = await CreateRegisteredClientAsync();
        var sampleResponse = await client.PostAsync("/api/receipts/sample", null);
        var sample = await sampleResponse.Content.ReadFromJsonAsync<ParsedReceiptDto>();
        Assert.NotNull(sample);

        var tasks = Enumerable.Range(0, 8)
            .Select(_ => client.PostAsJsonAsync($"/api/receipts/{sample.Id}/confirm", new ConfirmReceiptRequest()))
            .ToArray();

        var responses = await Task.WhenAll(tasks);

        Assert.Equal(1, responses.Count(r => r.StatusCode == HttpStatusCode.OK));
        Assert.Equal(7, responses.Count(r => r.StatusCode == HttpStatusCode.Conflict));

        var subs = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(subs);
        Assert.Single(subs);
    }

    [Fact]
    public async Task ConfirmAndDismiss_ConcurrentRequests_OnlyOneSucceedsAndStateIsConsistent()
    {
        var client = await CreateRegisteredClientAsync();
        var sampleResponse = await client.PostAsync("/api/receipts/sample", null);
        var sample = await sampleResponse.Content.ReadFromJsonAsync<ParsedReceiptDto>();
        Assert.NotNull(sample);

        var confirmTasks = Enumerable.Range(0, 5)
            .Select(_ => client.PostAsJsonAsync($"/api/receipts/{sample.Id}/confirm", new ConfirmReceiptRequest()));
        var dismissTasks = Enumerable.Range(0, 5)
            .Select(_ => client.PostAsync($"/api/receipts/{sample.Id}/dismiss", null));

        var responses = await Task.WhenAll(confirmTasks.Concat(dismissTasks));

        Assert.Equal(1, responses.Count(r => r.StatusCode == HttpStatusCode.OK));
        Assert.Equal(9, responses.Count(r => r.StatusCode == HttpStatusCode.Conflict));

        var allReceipts = await client.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts");
        Assert.NotNull(allReceipts);
        var stored = Assert.Single(allReceipts);

        var subs = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(subs);

        if (stored.Status == "confirmed")
        {
            Assert.Single(subs);
        }
        else
        {
            Assert.Equal("dismissed", stored.Status);
            Assert.Empty(subs);
        }
    }

    [Fact]
    public async Task GetReceipts_AppleAndGooglePlayWithoutCategory_InferOtherInsteadOfTools()
    {
        var client = await CreateRegisteredClientAsync();
        var me = await client.GetFromJsonAsync<AuthUserDto>("/api/auth/me");
        Assert.NotNull(me);

        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            db.ParsedReceipts.AddRange(
                new ParsedReceipt
                {
                    UserId = me.Id,
                    Provider = "apple",
                    ItemName = "Apple One",
                    Amount = 390m,
                    Currency = "TWD",
                    BillingDate = new DateOnly(2026, 12, 14),
                    GmailMessageId = $"apple-{Guid.NewGuid():N}",
                    RawSnippet = "Apple receipt",
                    Cycle = SubscriptionCycle.Monthly,
                    Category = "其他",
                    Status = ParsedReceiptStatus.Pending
                },
                new ParsedReceipt
                {
                    UserId = me.Id,
                    Provider = "google_play",
                    ItemName = "Google Play Pass",
                    Amount = 150m,
                    Currency = "TWD",
                    BillingDate = new DateOnly(2026, 12, 14),
                    GmailMessageId = $"gp-{Guid.NewGuid():N}",
                    RawSnippet = "Google Play receipt",
                    Cycle = SubscriptionCycle.Monthly,
                    Category = "其他",
                    Status = ParsedReceiptStatus.Pending
                });
            await db.SaveChangesAsync();
        }

        var pending = await client.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts?status=pending");
        Assert.NotNull(pending);
        Assert.Equal(2, pending.Count);
        Assert.All(pending, r => Assert.Equal("其他", r.Category));
    }

    [Fact]
    public async Task GetReceipts_NullCategoryInfersFromProvider_WhileExplicitOtherIsPreserved()
    {
        var client = await CreateRegisteredClientAsync();
        var me = await client.GetFromJsonAsync<AuthUserDto>("/api/auth/me");
        Assert.NotNull(me);

        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            db.ParsedReceipts.AddRange(
                new ParsedReceipt
                {
                    UserId = me.Id,
                    Provider = "netflix",
                    ItemName = "Netflix",
                    Amount = 390m,
                    Currency = "TWD",
                    BillingDate = new DateOnly(2026, 12, 14),
                    GmailMessageId = $"nf-null-{Guid.NewGuid():N}",
                    RawSnippet = "Netflix receipt",
                    Cycle = SubscriptionCycle.Monthly,
                    Category = null,
                    Status = ParsedReceiptStatus.Pending
                },
                new ParsedReceipt
                {
                    UserId = me.Id,
                    Provider = "netflix",
                    ItemName = "Netflix Gift",
                    Amount = 200m,
                    Currency = "TWD",
                    BillingDate = new DateOnly(2026, 12, 14),
                    GmailMessageId = $"nf-other-{Guid.NewGuid():N}",
                    RawSnippet = "Netflix explicit other",
                    Cycle = SubscriptionCycle.Monthly,
                    Category = "其他",
                    Status = ParsedReceiptStatus.Pending
                });
            await db.SaveChangesAsync();
        }

        var pending = await client.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts?status=pending");
        Assert.NotNull(pending);
        Assert.Contains(pending, r => r.ItemName == "Netflix" && r.Category == "影音");
        Assert.Contains(pending, r => r.ItemName == "Netflix Gift" && r.Category == "其他");
    }

    [Fact]
    public async Task ConfirmReceipt_PriceHike_UpdatesExistingSubscriptionInsteadOfDuplicating()
    {
        var client = await CreateRegisteredClientAsync();
        var me = await client.GetFromJsonAsync<AuthUserDto>("/api/auth/me");
        Assert.NotNull(me);

        await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest("Netflix", 390m, "TWD", "monthly", 15, null, "影音", 3, new DateOnly(2026, 6, 1), "舊備註"));

        Guid hikeReceiptId;
        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            var r = new ParsedReceipt
            {
                UserId = me.Id,
                Provider = "netflix",
                ItemName = "Netflix",
                Amount = 490m,
                Currency = "TWD",
                BillingDate = new DateOnly(2026, 12, 15),
                NextBillingDate = new DateOnly(2027, 1, 15),
                GmailMessageId = $"hike-{Guid.NewGuid():N}",
                RawSnippet = "Netflix 漲價通知 NT$490",
                Cycle = SubscriptionCycle.Monthly,
                Category = "影音",
                Status = ParsedReceiptStatus.Pending
            };
            db.ParsedReceipts.Add(r);
            await db.SaveChangesAsync();
            hikeReceiptId = r.Id;
        }

        var pending = await client.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts?status=pending");
        Assert.NotNull(pending);
        Assert.Single(pending);
        Assert.Equal(390m, pending[0].MatchedExistingAmount);

        var confirmRes = await client.PostAsJsonAsync($"/api/receipts/{hikeReceiptId}/confirm", new ConfirmReceiptRequest());
        Assert.Equal(HttpStatusCode.OK, confirmRes.StatusCode);
        var confirmed = await confirmRes.Content.ReadFromJsonAsync<ConfirmReceiptResponse>();
        Assert.NotNull(confirmed);
        Assert.True(confirmed.MergedWithExisting);
        Assert.Equal(490m, confirmed.Subscription.Amount);

        var subs = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(subs);
        Assert.Single(subs);
        Assert.Equal(490m, subs[0].Amount);
    }

    [Fact]
    public async Task DemoDailyReset_ClearsParsedReceiptsAndReminderLogs()
    {
        var client = factory.CreateClient();
        var demoAuthRes = await client.PostAsync("/api/auth/demo", null);
        var auth = await demoAuthRes.Content.ReadFromJsonAsync<AuthResponse>();
        Assert.NotNull(auth);

        client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", auth.AccessToken);

        await client.PostAsync("/api/receipts/sample", null);
        var pendingBefore = await client.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts?status=pending");
        Assert.NotNull(pendingBefore);
        Assert.NotEmpty(pendingBefore);

        using (var scope = factory.Services.CreateScope())
        {
            var userManager = scope.ServiceProvider.GetRequiredService<UserManager<ApplicationUser>>();
            var demoUser = await userManager.FindByEmailAsync(DemoAccountDefaults.Email);
            Assert.NotNull(demoUser);
            demoUser.LastDemoResetDate = DemoDataSeeder.GetTaipeiToday().AddDays(-1);
            await userManager.UpdateAsync(demoUser);
        }

        await client.GetAsync("/api/subscriptions");

        var pendingAfter = await client.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts?status=pending");
        Assert.NotNull(pendingAfter);
        Assert.Empty(pendingAfter);
    }

    [Fact]
    public async Task ConfirmReceipt_NormalizesPlanSuffixesAndCase_WhenMergingIntoActiveSubscription()
    {
        var client = await CreateRegisteredClientAsync();

        var createRes = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest(
                "Spotify",
                149.00m,
                "TWD",
                "monthly",
                20,
                null,
                "音樂",
                3,
                new DateOnly(2026, 12, 20),
                null));
        Assert.Equal(HttpStatusCode.Created, createRes.StatusCode);

        var profile = await client.GetFromJsonAsync<AuthUserDto>("/api/auth/me");
        Assert.NotNull(profile);

        var r1Id = Guid.NewGuid();
        var r2Id = Guid.NewGuid();
        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            db.ParsedReceipts.AddRange(
                new ParsedReceipt
                {
                    Id = r1Id,
                    UserId = profile.Id,
                    Provider = "spotify",
                    ItemName = "Spotify Premium",
                    Amount = 169.00m,
                    Currency = "TWD",
                    BillingDate = new DateOnly(2026, 12, 20),
                    GmailMessageId = $"msg-sp-prem-{Guid.NewGuid():N}",
                    RawSnippet = "Spotify Premium NT$169",
                    Cycle = SubscriptionCycle.Monthly,
                    Status = ParsedReceiptStatus.Pending,
                    CreatedAt = DateTimeOffset.UtcNow
                },
                new ParsedReceipt
                {
                    Id = r2Id,
                    UserId = profile.Id,
                    Provider = "spotify",
                    ItemName = "spotify",
                    Amount = 179.00m,
                    Currency = "TWD",
                    BillingDate = new DateOnly(2026, 12, 21),
                    GmailMessageId = $"msg-sp-lower-{Guid.NewGuid():N}",
                    RawSnippet = "spotify NT$179",
                    Cycle = SubscriptionCycle.Monthly,
                    Status = ParsedReceiptStatus.Pending,
                    CreatedAt = DateTimeOffset.UtcNow
                });
            await db.SaveChangesAsync();
        }

        var pending = await client.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts?status=pending");
        Assert.NotNull(pending);
        Assert.Equal(2, pending.Count);
        Assert.All(pending, item => Assert.Equal(149.00m, item.MatchedExistingAmount));

        var confirm1 = await client.PostAsJsonAsync($"/api/receipts/{r1Id}/confirm", new ConfirmReceiptRequest());
        Assert.Equal(HttpStatusCode.OK, confirm1.StatusCode);
        var body1 = await confirm1.Content.ReadFromJsonAsync<ConfirmReceiptResponse>();
        Assert.NotNull(body1);
        Assert.True(body1.MergedWithExisting);
        Assert.Equal("Spotify", body1.Subscription.Name);
        Assert.Equal(169.00m, body1.Subscription.Amount);

        var confirm2 = await client.PostAsJsonAsync($"/api/receipts/{r2Id}/confirm", new ConfirmReceiptRequest());
        Assert.Equal(HttpStatusCode.OK, confirm2.StatusCode);
        var body2 = await confirm2.Content.ReadFromJsonAsync<ConfirmReceiptResponse>();
        Assert.NotNull(body2);
        Assert.True(body2.MergedWithExisting);
        Assert.Equal("Spotify", body2.Subscription.Name);
        Assert.Equal(179.00m, body2.Subscription.Amount);

        var subs = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(subs);
        Assert.Single(subs);
        Assert.Equal("Spotify", subs[0].Name);
        Assert.Equal(179.00m, subs[0].Amount);
    }

    [Fact]
    public async Task ConfirmReceipt_MergesNetflixStandardAndAttachedChinesePlan_ButKeepsAppleMusicAndAppleTvSeparate()
    {
        var client = await CreateRegisteredClientAsync();

        var createNetflix = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest(
                "Netflix",
                390.00m,
                "TWD",
                "monthly",
                15,
                null,
                "影音",
                3,
                new DateOnly(2026, 12, 15),
                null));
        Assert.Equal(HttpStatusCode.Created, createNetflix.StatusCode);

        var createAppleMusic = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest(
                "Apple Music",
                165.00m,
                "TWD",
                "monthly",
                10,
                null,
                "音樂",
                3,
                new DateOnly(2026, 12, 10),
                null));
        Assert.Equal(HttpStatusCode.Created, createAppleMusic.StatusCode);

        var profile = await client.GetFromJsonAsync<AuthUserDto>("/api/auth/me");
        Assert.NotNull(profile);

        var nfStandardId = Guid.NewGuid();
        var nfChineseId = Guid.NewGuid();
        var appleTvId = Guid.NewGuid();

        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            db.ParsedReceipts.AddRange(
                new ParsedReceipt
                {
                    Id = nfStandardId,
                    UserId = profile.Id,
                    Provider = "netflix",
                    ItemName = "Netflix Standard",
                    Amount = 420.00m,
                    Currency = "TWD",
                    BillingDate = new DateOnly(2026, 12, 15),
                    GmailMessageId = $"msg-nf-std-{Guid.NewGuid():N}",
                    RawSnippet = "Netflix Standard NT$420",
                    Cycle = SubscriptionCycle.Monthly,
                    Status = ParsedReceiptStatus.Pending,
                    CreatedAt = DateTimeOffset.UtcNow
                },
                new ParsedReceipt
                {
                    Id = nfChineseId,
                    UserId = profile.Id,
                    Provider = "netflix",
                    ItemName = "Netflix標準方案",
                    Amount = 460.00m,
                    Currency = "TWD",
                    BillingDate = new DateOnly(2026, 12, 16),
                    GmailMessageId = $"msg-nf-zh-{Guid.NewGuid():N}",
                    RawSnippet = "Netflix標準方案 NT$460",
                    Cycle = SubscriptionCycle.Monthly,
                    Status = ParsedReceiptStatus.Pending,
                    CreatedAt = DateTimeOffset.UtcNow
                },
                new ParsedReceipt
                {
                    Id = appleTvId,
                    UserId = profile.Id,
                    Provider = "apple",
                    ItemName = "Apple TV",
                    Amount = 250.00m,
                    Currency = "TWD",
                    BillingDate = new DateOnly(2026, 12, 18),
                    GmailMessageId = $"msg-apple-tv-{Guid.NewGuid():N}",
                    RawSnippet = "Apple TV NT$250",
                    Cycle = SubscriptionCycle.Monthly,
                    Status = ParsedReceiptStatus.Pending,
                    CreatedAt = DateTimeOffset.UtcNow
                });
            await db.SaveChangesAsync();
        }

        var c1 = await client.PostAsJsonAsync($"/api/receipts/{nfStandardId}/confirm", new ConfirmReceiptRequest());
        Assert.Equal(HttpStatusCode.OK, c1.StatusCode);
        var b1 = await c1.Content.ReadFromJsonAsync<ConfirmReceiptResponse>();
        Assert.NotNull(b1);
        Assert.True(b1.MergedWithExisting);
        Assert.Equal("Netflix", b1.Subscription.Name);
        Assert.Equal(420.00m, b1.Subscription.Amount);

        var c2 = await client.PostAsJsonAsync($"/api/receipts/{nfChineseId}/confirm", new ConfirmReceiptRequest());
        Assert.Equal(HttpStatusCode.OK, c2.StatusCode);
        var b2 = await c2.Content.ReadFromJsonAsync<ConfirmReceiptResponse>();
        Assert.NotNull(b2);
        Assert.True(b2.MergedWithExisting);
        Assert.Equal("Netflix", b2.Subscription.Name);
        Assert.Equal(460.00m, b2.Subscription.Amount);

        var c3 = await client.PostAsJsonAsync($"/api/receipts/{appleTvId}/confirm", new ConfirmReceiptRequest("影音", "monthly"));
        Assert.Equal(HttpStatusCode.OK, c3.StatusCode);
        var b3 = await c3.Content.ReadFromJsonAsync<ConfirmReceiptResponse>();
        Assert.NotNull(b3);
        Assert.False(b3.MergedWithExisting);
        Assert.Equal("Apple TV", b3.Subscription.Name);

        var subs = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(subs);
        Assert.Equal(3, subs.Count);
        Assert.Contains(subs, s => s.Name == "Netflix" && s.Amount == 460.00m);
        Assert.Contains(subs, s => s.Name == "Apple Music" && s.Amount == 165.00m);
        Assert.Contains(subs, s => s.Name == "Apple TV" && s.Amount == 250.00m);
    }

    [Fact]
    public async Task ConfirmReceipt_StripsCycleSuffix_WhenDemoICloudPlusReceivesYearlyReceipt()
    {
        var client = factory.CreateClient();
        var demoAuthRes = await client.PostAsync("/api/auth/demo", null);
        var auth = await demoAuthRes.Content.ReadFromJsonAsync<AuthResponse>();
        Assert.NotNull(auth);
        client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", auth.AccessToken);

        var profile = await client.GetFromJsonAsync<AuthUserDto>("/api/auth/me");
        Assert.NotNull(profile);

        var icloudReceiptId = Guid.NewGuid();
        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            db.ParsedReceipts.Add(new ParsedReceipt
            {
                Id = icloudReceiptId,
                UserId = profile.Id,
                Provider = "apple",
                ItemName = "iCloud+ 年繳",
                Amount = 900.00m,
                Currency = "TWD",
                BillingDate = new DateOnly(2026, 12, 10),
                GmailMessageId = $"msg-icloud-yr-{Guid.NewGuid():N}",
                RawSnippet = "iCloud+ 年繳 NT$900",
                Cycle = SubscriptionCycle.Yearly,
                Status = ParsedReceiptStatus.Pending,
                CreatedAt = DateTimeOffset.UtcNow
            });
            await db.SaveChangesAsync();
        }

        var confirmRes = await client.PostAsJsonAsync($"/api/receipts/{icloudReceiptId}/confirm", new ConfirmReceiptRequest());
        Assert.Equal(HttpStatusCode.OK, confirmRes.StatusCode);
        var body = await confirmRes.Content.ReadFromJsonAsync<ConfirmReceiptResponse>();
        Assert.NotNull(body);
        Assert.True(body.MergedWithExisting);
        Assert.Equal("iCloud+", body.Subscription.Name);
        Assert.Equal(900.00m, body.Subscription.Amount);

        var subs = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(subs);
        Assert.Single(subs, s => s.Name == "iCloud+");
    }

    [Fact]
    public async Task GetReceipts_InfersCategoryFromServiceNameBeforeProvider_WhenCategoryIsNull()
    {
        var client = await CreateRegisteredClientAsync();
        var profile = await client.GetFromJsonAsync<AuthUserDto>("/api/auth/me");
        Assert.NotNull(profile);

        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            db.ParsedReceipts.AddRange(
                new ParsedReceipt
                {
                    Id = Guid.NewGuid(),
                    UserId = profile.Id,
                    Provider = "google_play",
                    ItemName = "YouTube",
                    Amount = 199.00m,
                    Currency = "TWD",
                    BillingDate = new DateOnly(2026, 12, 15),
                    GmailMessageId = $"msg-gp-yt-{Guid.NewGuid():N}",
                    RawSnippet = "YouTube NT$199",
                    Cycle = SubscriptionCycle.Monthly,
                    Category = null,
                    Status = ParsedReceiptStatus.Pending,
                    CreatedAt = DateTimeOffset.UtcNow
                },
                new ParsedReceipt
                {
                    Id = Guid.NewGuid(),
                    UserId = profile.Id,
                    Provider = "apple",
                    ItemName = "Spotify",
                    Amount = 149.00m,
                    Currency = "TWD",
                    BillingDate = new DateOnly(2026, 12, 20),
                    GmailMessageId = $"msg-apple-sp-{Guid.NewGuid():N}",
                    RawSnippet = "Spotify NT$149",
                    Cycle = SubscriptionCycle.Monthly,
                    Category = null,
                    Status = ParsedReceiptStatus.Pending,
                    CreatedAt = DateTimeOffset.UtcNow
                });
            await db.SaveChangesAsync();
        }

        var pending = await client.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts?status=pending");
        Assert.NotNull(pending);
        Assert.Equal(2, pending.Count);
        Assert.Equal("影音", pending.Single(r => r.ItemName == "YouTube").Category);
        Assert.Equal("音樂", pending.Single(r => r.ItemName == "Spotify").Category);
    }

    [Fact]
    public async Task ConfirmReceipt_DifferentCurrency_CreatesSeparateSubscriptionAndExcludesNonTwdFromSummary()
    {
        var client = await CreateRegisteredClientAsync();

        var createRes = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest(
                "YouTube",
                199.00m,
                "TWD",
                "monthly",
                25,
                null,
                "影音",
                3,
                new DateOnly(2026, 12, 25),
                null));
        Assert.Equal(HttpStatusCode.Created, createRes.StatusCode);

        var profile = await client.GetFromJsonAsync<AuthUserDto>("/api/auth/me");
        Assert.NotNull(profile);

        var usdReceiptId = Guid.NewGuid();
        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            db.ParsedReceipts.Add(new ParsedReceipt
            {
                Id = usdReceiptId,
                UserId = profile.Id,
                Provider = "youtube",
                ItemName = "YouTube",
                Amount = 13.99m,
                Currency = "USD",
                BillingDate = new DateOnly(2026, 12, 25),
                GmailMessageId = $"msg-yt-usd-{Guid.NewGuid():N}",
                RawSnippet = "YouTube Premium US$13.99",
                Cycle = SubscriptionCycle.Monthly,
                Category = "影音",
                Status = ParsedReceiptStatus.Pending,
                CreatedAt = DateTimeOffset.UtcNow
            });
            await db.SaveChangesAsync();
        }

        var pending = await client.GetFromJsonAsync<List<ParsedReceiptDto>>("/api/receipts?status=pending");
        Assert.NotNull(pending);
        var dto = Assert.Single(pending);
        Assert.Null(dto.MatchedSubscriptionId);
        Assert.Null(dto.MatchedExistingAmount);
        Assert.Equal("TWD", dto.MatchedDifferentCurrency);

        var confirmRes = await client.PostAsJsonAsync($"/api/receipts/{usdReceiptId}/confirm", new ConfirmReceiptRequest());
        Assert.Equal(HttpStatusCode.OK, confirmRes.StatusCode);
        var confirmed = await confirmRes.Content.ReadFromJsonAsync<ConfirmReceiptResponse>();
        Assert.NotNull(confirmed);
        Assert.False(confirmed.MergedWithExisting);
        Assert.Equal("USD", confirmed.Subscription.Currency);
        Assert.Equal(13.99m, confirmed.Subscription.Amount);

        var subs = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(subs);
        Assert.Equal(2, subs.Count);
        Assert.Contains(subs, s => s.Name == "YouTube" && s.Currency == "TWD" && s.Amount == 199.00m);
        Assert.Contains(subs, s => s.Name == "YouTube" && s.Currency == "USD" && s.Amount == 13.99m);

        var summary = await client.GetFromJsonAsync<SubscriptionSummaryDto>("/api/subscriptions/summary");
        Assert.NotNull(summary);
        Assert.Equal(199.00m, summary.MonthlyTotal);
    }

    [Fact]
    public async Task DismissReceipt_KeepsRowAsDismissed_AndUserIdForeignKeyUsesCascadeDelete()
    {
        var client = await CreateRegisteredClientAsync();
        var profile = await client.GetFromJsonAsync<AuthUserDto>("/api/auth/me");
        Assert.NotNull(profile);

        var sampleRes = await client.PostAsync("/api/receipts/sample", null);
        Assert.Equal(HttpStatusCode.Created, sampleRes.StatusCode);
        var sample = await sampleRes.Content.ReadFromJsonAsync<ParsedReceiptDto>();
        Assert.NotNull(sample);

        var dismissRes = await client.PostAsync($"/api/receipts/{sample.Id}/dismiss", null);
        Assert.Equal(HttpStatusCode.OK, dismissRes.StatusCode);

        using var scope = factory.Services.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();

        var entity = await db.ParsedReceipts.FirstOrDefaultAsync(r => r.Id == sample.Id);
        Assert.NotNull(entity);
        Assert.Equal(ParsedReceiptStatus.Dismissed, entity.Status);

        var entityType = db.Model.FindEntityType(typeof(ParsedReceipt));
        Assert.NotNull(entityType);
        var fk = entityType.GetForeignKeys().SingleOrDefault(f =>
            f.Properties.Any(p => p.Name == nameof(ParsedReceipt.UserId)));
        Assert.NotNull(fk);
        Assert.Equal(DeleteBehavior.Cascade, fk.DeleteBehavior);
    }

    [Fact]
    public async Task Duolingo_And_DuolingoSuper_MergeOnConfirm()
    {
        var client = await CreateRegisteredClientAsync();
        var profile = await client.GetFromJsonAsync<AuthUserDto>("/api/auth/me");
        Assert.NotNull(profile);

        var createSub = await client.PostAsJsonAsync(
            "/api/subscriptions",
            new CreateSubscriptionRequest(
                Name: "Duolingo",
                Amount: 240.00m,
                Currency: "TWD",
                Cycle: "monthly",
                BillingDay: 15,
                BillingMonth: null,
                Category: "工具",
                RemindBeforeDays: 3,
                StartDate: new DateOnly(2026, 12, 1),
                Notes: null));
        Assert.Equal(HttpStatusCode.Created, createSub.StatusCode);

        var receiptId = Guid.NewGuid();
        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
            db.ParsedReceipts.Add(new ParsedReceipt
            {
                Id = receiptId,
                UserId = profile.Id,
                Provider = "google_play",
                ItemName = "Duolingo Super",
                Amount = 300.00m,
                Currency = "TWD",
                BillingDate = new DateOnly(2026, 12, 15),
                NextBillingDate = new DateOnly(2027, 1, 15),
                GmailMessageId = $"msg-duolingo-{Guid.NewGuid():N}",
                RawSnippet = "Item: Duolingo Super NT$300",
                Cycle = SubscriptionCycle.Monthly,
                Category = "工具",
                Status = ParsedReceiptStatus.Pending,
                CreatedAt = DateTimeOffset.UtcNow,
            });
            await db.SaveChangesAsync();
        }

        var confirmRes = await client.PostAsJsonAsync(
            $"/api/receipts/{receiptId}/confirm",
            new ConfirmReceiptRequest("工具", "monthly"));
        Assert.Equal(HttpStatusCode.OK, confirmRes.StatusCode);
        var confirmed = await confirmRes.Content.ReadFromJsonAsync<ConfirmReceiptResponse>();
        Assert.NotNull(confirmed);
        Assert.True(confirmed.MergedWithExisting);
        Assert.Equal(300.00m, confirmed.Subscription.Amount);

        var subs = await client.GetFromJsonAsync<List<SubscriptionDto>>("/api/subscriptions");
        Assert.NotNull(subs);
        Assert.Single(subs);
    }
}

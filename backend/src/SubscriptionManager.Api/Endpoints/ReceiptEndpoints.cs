using System.Security.Claims;
using Microsoft.EntityFrameworkCore;
using SubscriptionManager.Api.Contracts;
using SubscriptionManager.Core.Entities;
using SubscriptionManager.Core.Services;
using SubscriptionManager.Infrastructure.Persistence;

namespace SubscriptionManager.Api.Endpoints;

public static class ReceiptEndpoints
{
    private static readonly HashSet<string> AllowedCategories =
        ["影音", "音樂", "雲端", "工具", "遊戲", "其他"];

    public static void MapReceiptEndpoints(this IEndpointRouteBuilder app)
    {
        var group = app.MapGroup("/api/receipts").RequireAuthorization();

        group.MapGet("/", async (
            string? status,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            var query = db.ParsedReceipts.Where(r => r.UserId == userId);

            if (!string.IsNullOrWhiteSpace(status))
            {
                switch (status.Trim().ToLowerInvariant())
                {
                    case "pending":
                        query = query.Where(r => r.Status == ParsedReceiptStatus.Pending);
                        break;
                    case "confirmed":
                        query = query.Where(r => r.Status == ParsedReceiptStatus.Confirmed);
                        break;
                    case "dismissed":
                        query = query.Where(r => r.Status == ParsedReceiptStatus.Dismissed);
                        break;
                    default:
                        return Results.BadRequest(new { message = "status 必須為 pending、confirmed 或 dismissed。" });
                }
            }

            var items = await query
                .OrderByDescending(r => r.CreatedAt)
                .Select(r => ToDto(r))
                .ToListAsync(ct);

            return Results.Ok(items);
        });

        group.MapPost("/sample", async (
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            var today = SubscriptionCalculator.GetTaipeiToday();
            var nextDate = SubscriptionCalculator.CalculateNextBillingDate(
                SubscriptionCycle.Monthly,
                today.Day,
                null,
                today,
                today.AddDays(1));

            var receipt = new ParsedReceipt
            {
                UserId = userId,
                Provider = "spotify",
                ItemName = "Spotify Duo",
                Amount = 198.00m,
                Currency = "TWD",
                BillingDate = today,
                NextBillingDate = nextDate,
                GmailMessageId = $"sample-{Guid.NewGuid():N}",
                RawSnippet = $"Spotify 扣款收據：Spotify Duo NT$198，下次扣款日 {nextDate:yyyy/MM/dd}。",
                Status = ParsedReceiptStatus.Pending,
                CreatedAt = DateTimeOffset.UtcNow
            };

            db.ParsedReceipts.Add(receipt);
            await db.SaveChangesAsync(ct);

            return Results.Created($"/api/receipts/{receipt.Id}", ToDto(receipt));
        });

        group.MapPost("/{id:guid}/confirm", async (
            Guid id,
            ConfirmReceiptRequest? request,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            var receipt = await db.ParsedReceipts
                .FirstOrDefaultAsync(r => r.Id == id && r.UserId == userId, ct);

            if (receipt is null)
            {
                return Results.NotFound();
            }

            if (receipt.Status != ParsedReceiptStatus.Pending)
            {
                return Results.BadRequest(new { message = "此收據已處理過。" });
            }

            var category = InferCategory(receipt.Provider, request?.Category);
            if (!AllowedCategories.Contains(category))
            {
                return Results.BadRequest(new { message = "請選擇有效的分類。" });
            }

            var cycle = SubscriptionCycle.Monthly;
            if (!string.IsNullOrWhiteSpace(request?.Cycle))
            {
                switch (request.Cycle.Trim().ToLowerInvariant())
                {
                    case "monthly":
                        cycle = SubscriptionCycle.Monthly;
                        break;
                    case "quarterly":
                        cycle = SubscriptionCycle.Quarterly;
                        break;
                    case "yearly":
                        cycle = SubscriptionCycle.Yearly;
                        break;
                    default:
                        return Results.BadRequest(new { message = "扣款週期必須為 monthly、quarterly 或 yearly。" });
                }
            }

            var today = SubscriptionCalculator.GetTaipeiToday();
            var now = DateTimeOffset.UtcNow;
            var billingAnchor = receipt.NextBillingDate ?? receipt.BillingDate;
            var billingDay = billingAnchor.Day;

            var existing = await db.Subscriptions
                .FirstOrDefaultAsync(s =>
                    s.UserId == userId
                    && !s.IsDeleted
                    && s.Status == SubscriptionStatus.Active
                    && (s.GmailMessageId == receipt.GmailMessageId
                        || (s.Name.ToLower() == receipt.ItemName.Trim().ToLower()
                            && s.Amount == receipt.Amount
                            && s.BillingDay == billingDay)),
                    ct);

            Subscription subscription;
            var merged = false;

            if (existing is not null)
            {
                existing.GmailMessageId ??= receipt.GmailMessageId;
                existing.UpdatedAt = now;
                subscription = existing;
                merged = true;
            }
            else
            {
                subscription = new Subscription
                {
                    UserId = userId,
                    Name = receipt.ItemName.Trim(),
                    Amount = decimal.Round(receipt.Amount, 2, MidpointRounding.AwayFromZero),
                    Currency = receipt.Currency,
                    Cycle = cycle,
                    BillingDay = billingDay,
                    BillingMonth = cycle == SubscriptionCycle.Yearly ? billingAnchor.Month : null,
                    Category = category,
                    Status = SubscriptionStatus.Active,
                    RemindBeforeDays = 3,
                    StartDate = receipt.BillingDate,
                    Source = "gmail",
                    GmailMessageId = receipt.GmailMessageId,
                    CreatedAt = now,
                    UpdatedAt = now
                };
                db.Subscriptions.Add(subscription);
            }

            receipt.Status = ParsedReceiptStatus.Confirmed;
            await db.SaveChangesAsync(ct);

            var nextDate = SubscriptionCalculator.CalculateNextBillingDate(
                subscription.Cycle,
                subscription.BillingDay,
                subscription.BillingMonth,
                subscription.StartDate,
                today);

            var subDto = new SubscriptionDto(
                subscription.Id,
                subscription.Name,
                subscription.Amount,
                subscription.Currency,
                subscription.Cycle.ToString().ToLowerInvariant(),
                subscription.BillingDay,
                subscription.BillingMonth,
                subscription.Category,
                subscription.Status.ToString().ToLowerInvariant(),
                subscription.RemindBeforeDays,
                subscription.StartDate,
                subscription.LastUsedDate,
                SubscriptionCalculator.ToMonthlyEquivalent(subscription.Amount, subscription.Cycle),
                nextDate,
                nextDate.DayNumber - today.DayNumber,
                SubscriptionCalculator.ToYearlySavings(subscription.Amount, subscription.Cycle));

            return Results.Ok(new ConfirmReceiptResponse(ToDto(receipt), subDto, merged));
        });

        group.MapPost("/{id:guid}/dismiss", async (
            Guid id,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            var receipt = await db.ParsedReceipts
                .FirstOrDefaultAsync(r => r.Id == id && r.UserId == userId, ct);

            if (receipt is null)
            {
                return Results.NotFound();
            }

            if (receipt.Status != ParsedReceiptStatus.Pending)
            {
                return Results.BadRequest(new { message = "此收據已處理過。" });
            }

            receipt.Status = ParsedReceiptStatus.Dismissed;
            await db.SaveChangesAsync(ct);

            return Results.Ok(ToDto(receipt));
        });
    }

    private static bool TryGetUserId(ClaimsPrincipal principal, out Guid userId)
    {
        var idClaim = principal.FindFirstValue(ClaimTypes.NameIdentifier);
        return Guid.TryParse(idClaim, out userId);
    }

    private static string InferCategory(string provider, string? overrideCategory)
    {
        if (!string.IsNullOrWhiteSpace(overrideCategory))
        {
            return overrideCategory.Trim();
        }

        return provider.Trim().ToLowerInvariant() switch
        {
            "netflix" or "youtube" => "影音",
            "spotify" => "音樂",
            "apple" or "google_play" => "工具",
            _ => "其他"
        };
    }

    private static ParsedReceiptDto ToDto(ParsedReceipt r) =>
        new(
            r.Id,
            r.Provider,
            r.ItemName,
            r.Amount,
            r.Currency,
            r.BillingDate,
            r.NextBillingDate,
            r.GmailMessageId,
            r.RawSnippet,
            r.Status.ToString().ToLowerInvariant(),
            r.CreatedAt);
}

using System.Security.Claims;
using System.Text.RegularExpressions;
using Microsoft.EntityFrameworkCore;
using SubscriptionManager.Api.Contracts;
using SubscriptionManager.Core.Entities;
using SubscriptionManager.Core.Services;
using SubscriptionManager.Infrastructure.Persistence;

namespace SubscriptionManager.Api.Endpoints;

public static class ReceiptEndpoints
{
    private static readonly SemaphoreSlim InMemoryConfirmLock = new(1, 1);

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

            var receipts = (await query
                .OrderByDescending(r => r.CreatedAt)
                .ToListAsync(ct))
                .Where(r => r.Status != ParsedReceiptStatus.Unknown)
                .ToList();

            var activeSubs = await db.Subscriptions
                .Where(s => s.UserId == userId && !s.IsDeleted && s.Status == SubscriptionStatus.Active)
                .ToListAsync(ct);

            var activeByNameAndCurrency = activeSubs
                .GroupBy(s => (
                    Name: NormalizeSubscriptionName(s.Name),
                    Currency: s.Currency.Trim().ToUpperInvariant()))
                .ToDictionary(g => g.Key, g => g.First());

            var activeByName = activeSubs
                .GroupBy(s => NormalizeSubscriptionName(s.Name))
                .ToDictionary(g => g.Key, g => g.First());

            var dtos = receipts.Select(r =>
            {
                var normalizedName = NormalizeSubscriptionName(r.ItemName);
                var normalizedCur = r.Currency.Trim().ToUpperInvariant();
                if (activeByNameAndCurrency.TryGetValue((normalizedName, normalizedCur), out var matched))
                {
                    return ToDto(r, matched.Id, matched.Amount, null);
                }

                activeByName.TryGetValue(normalizedName, out var diffCurrencySub);
                return ToDto(r, null, null, diffCurrencySub?.Currency);
            }).ToList();

            return Results.Ok(dtos);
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
                Cycle = SubscriptionCycle.Monthly,
                Category = "音樂",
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

            if (db.Database.IsRelational())
            {
                await using var tx = await db.Database.BeginTransactionAsync(ct);
                var result = await ConfirmReceiptInternalAsync(id, userId, request, db, isRelational: true, ct);
                if (result.Commit)
                {
                    await tx.CommitAsync(ct);
                }
                return result.HttpResult;
            }

            await InMemoryConfirmLock.WaitAsync(ct);
            try
            {
                var result = await ConfirmReceiptInternalAsync(id, userId, request, db, isRelational: false, ct);
                return result.HttpResult;
            }
            finally
            {
                InMemoryConfirmLock.Release();
            }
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

            if (db.Database.IsRelational())
            {
                await using var tx = await db.Database.BeginTransactionAsync(ct);
                var result = await DismissReceiptInternalAsync(id, userId, db, isRelational: true, ct);
                if (result.Commit)
                {
                    await tx.CommitAsync(ct);
                }
                return result.HttpResult;
            }

            await InMemoryConfirmLock.WaitAsync(ct);
            try
            {
                var result = await DismissReceiptInternalAsync(id, userId, db, isRelational: false, ct);
                return result.HttpResult;
            }
            finally
            {
                InMemoryConfirmLock.Release();
            }
        });
    }

    private static async Task<(IResult HttpResult, bool Commit)> DismissReceiptInternalAsync(
        Guid id,
        Guid userId,
        ApplicationDbContext db,
        bool isRelational,
        CancellationToken ct)
    {
        var receipt = await db.ParsedReceipts
            .FirstOrDefaultAsync(r => r.Id == id && r.UserId == userId, ct);

        if (receipt is null)
        {
            return (Results.NotFound(), false);
        }

        if (receipt.Status == ParsedReceiptStatus.Unknown)
        {
            return (Results.BadRequest(new { message = "收據狀態無效。" }), false);
        }

        if (receipt.Status != ParsedReceiptStatus.Pending)
        {
            return (Results.Conflict(new { message = "此收據已處理過。" }), false);
        }

        if (isRelational)
        {
            var updatedRows = await db.ParsedReceipts
                .Where(r => r.Id == id && r.UserId == userId && r.Status == ParsedReceiptStatus.Pending)
                .ExecuteUpdateAsync(s => s.SetProperty(r => r.Status, ParsedReceiptStatus.Dismissed), ct);

            if (updatedRows == 0)
            {
                return (Results.Conflict(new { message = "此收據已處理過。" }), false);
            }
        }
        else
        {
            receipt.Status = ParsedReceiptStatus.Dismissed;
            await db.SaveChangesAsync(ct);
        }

        receipt.Status = ParsedReceiptStatus.Dismissed;
        return (Results.Ok(ToDto(receipt)), true);
    }

    private static async Task<(IResult HttpResult, bool Commit)> ConfirmReceiptInternalAsync(
        Guid id,
        Guid userId,
        ConfirmReceiptRequest? request,
        ApplicationDbContext db,
        bool isRelational,
        CancellationToken ct)
    {
        var receipt = await db.ParsedReceipts
            .FirstOrDefaultAsync(r => r.Id == id && r.UserId == userId, ct);

        if (receipt is null)
        {
            return (Results.NotFound(), false);
        }

        if (receipt.Status == ParsedReceiptStatus.Unknown)
        {
            return (Results.BadRequest(new { message = "收據狀態無效。" }), false);
        }

        if (receipt.Status != ParsedReceiptStatus.Pending)
        {
            return (Results.Conflict(new { message = "此收據已處理過。" }), false);
        }

        var category = !string.IsNullOrWhiteSpace(request?.Category)
            ? request.Category.Trim()
            : InferCategory(receipt.Provider, receipt.ItemName, receipt.Category);
        var cycleText = !string.IsNullOrWhiteSpace(request?.Cycle)
            ? request.Cycle.Trim()
            : receipt.Cycle.ToString().ToLowerInvariant();

        var billingAnchor = receipt.NextBillingDate ?? receipt.BillingDate;
        var billingDay = billingAnchor.Day;
        int? billingMonth = cycleText.Equals("yearly", StringComparison.OrdinalIgnoreCase)
            ? billingAnchor.Month
            : null;

        var validationError = SubscriptionEndpoints.ValidateRequest(
            receipt.ItemName,
            receipt.Amount,
            receipt.Currency,
            cycleText,
            billingDay,
            billingMonth,
            category,
            notesInput: null,
            out var cycle,
            out var normalizedCurrency,
            out _);

        if (validationError is not null)
        {
            return (Results.BadRequest(new { message = validationError }), false);
        }

        if (SubscriptionEndpoints.ValidateStartDate(receipt.BillingDate) is { } startDateError)
        {
            return (Results.BadRequest(new { message = startDateError }), false);
        }

        if (isRelational)
        {
            var updatedRows = await db.ParsedReceipts
                .Where(r => r.Id == id && r.UserId == userId && r.Status == ParsedReceiptStatus.Pending)
                .ExecuteUpdateAsync(s => s.SetProperty(r => r.Status, ParsedReceiptStatus.Confirmed), ct);

            if (updatedRows == 0)
            {
                return (Results.Conflict(new { message = "此收據已處理過。" }), false);
            }
        }
        else
        {
            receipt.Status = ParsedReceiptStatus.Confirmed;
        }

        var today = SubscriptionCalculator.GetTaipeiToday();
        var now = DateTimeOffset.UtcNow;

        var normalizedTarget = NormalizeSubscriptionName(receipt.ItemName);
        var activeSubs = await db.Subscriptions
            .Where(s => s.UserId == userId && !s.IsDeleted && s.Status == SubscriptionStatus.Active)
            .ToListAsync(ct);

        var existing = activeSubs
            .FirstOrDefault(s =>
                NormalizeSubscriptionName(s.Name) == normalizedTarget
                && string.Equals(s.Currency.Trim(), normalizedCurrency, StringComparison.OrdinalIgnoreCase));

        Subscription subscription;
        var merged = false;

        if (existing is not null)
        {
            existing.Amount = decimal.Round(receipt.Amount, 2, MidpointRounding.AwayFromZero);
            existing.BillingDay = billingDay;
            existing.GmailMessageId = receipt.GmailMessageId;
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
                Currency = normalizedCurrency,
                Cycle = cycle,
                BillingDay = billingDay,
                BillingMonth = billingMonth,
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

        receipt.Status = ParsedReceiptStatus.Confirmed;
        return (Results.Ok(new ConfirmReceiptResponse(ToDto(receipt), subDto, merged)), true);
    }

    private static bool TryGetUserId(ClaimsPrincipal principal, out Guid userId)
    {
        var idClaim = principal.FindFirstValue(ClaimTypes.NameIdentifier);
        return Guid.TryParse(idClaim, out userId);
    }

    private static readonly Regex AttachedPlanSuffixRegex = new(
        @"(?:\d+\s*(?:gb|tb)|(?:個人|家庭|雙人|學生|高級|標準|基本)?方案|個人|家庭|雙人|學生|高級|標準|基本|年繳|年額|月繳|季繳|annual|yearly|monthly|quarterly)$",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static readonly HashSet<string> PlanSuffixTokens = new(StringComparer.OrdinalIgnoreCase)
    {
        "premium", "standard", "basic", "family", "duo", "student", "individual",
        "plus", "pro", "super", "plan", "annual", "yearly", "monthly", "quarterly",
        "方案", "個人", "家庭", "雙人", "學生", "高級", "標準", "基本", "年繳", "年額", "月繳", "季繳"
    };

    private static string NormalizeSubscriptionName(string name)
    {
        var cleaned = name.Trim().Replace("+", " ");
        cleaned = Regex.Replace(cleaned, @"\b\d+\s*(?:gb|tb)\b", " ", RegexOptions.IgnoreCase);
        var tokens = cleaned
            .Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries)
            .Where(t => !PlanSuffixTokens.Contains(t));
        var joined = string.Concat(tokens).ToLowerInvariant();
        while (true)
        {
            var stripped = AttachedPlanSuffixRegex.Replace(joined, string.Empty);
            if (stripped == joined || string.IsNullOrEmpty(stripped))
            {
                break;
            }
            joined = stripped;
        }

        return string.IsNullOrEmpty(joined)
            ? name.Trim().ToLowerInvariant()
            : joined;
    }

    private static string InferCategory(string provider, string itemName, string? currentCategory)
    {
        if (!string.IsNullOrWhiteSpace(currentCategory))
        {
            return currentCategory.Trim();
        }

        var normalizedItem = itemName.Trim().ToLowerInvariant();
        if (normalizedItem.Contains("youtube music") || normalizedItem.Contains("spotify") || normalizedItem.Contains("apple music"))
        {
            return "音樂";
        }
        if (normalizedItem.Contains("netflix") || normalizedItem.Contains("youtube") || normalizedItem.Contains("apple tv") || normalizedItem.Contains("disney"))
        {
            return "影音";
        }
        if (normalizedItem.Contains("icloud") || normalizedItem.Contains("google one") || normalizedItem.Contains("dropbox"))
        {
            return "雲端";
        }
        if (normalizedItem.Contains("chatgpt") || normalizedItem.Contains("notion") || normalizedItem.Contains("github") || normalizedItem.Contains("microsoft 365"))
        {
            return "工具";
        }
        if (normalizedItem.Contains("arcade") || normalizedItem.Contains("xbox") || normalizedItem.Contains("playstation") || normalizedItem.Contains("nintendo"))
        {
            return "遊戲";
        }

        return provider.Trim().ToLowerInvariant() switch
        {
            "netflix" or "youtube" => "影音",
            "spotify" => "音樂",
            _ => "其他"
        };
    }

    private static ParsedReceiptDto ToDto(
        ParsedReceipt r,
        Guid? matchedSubscriptionId = null,
        decimal? matchedExistingAmount = null,
        string? matchedDifferentCurrency = null) =>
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
            r.Cycle.ToString().ToLowerInvariant(),
            InferCategory(r.Provider, r.ItemName, r.Category),
            r.Status.ToString().ToLowerInvariant(),
            r.CreatedAt,
            matchedSubscriptionId,
            matchedExistingAmount,
            matchedDifferentCurrency);
}

using System.Security.Claims;
using Microsoft.AspNetCore.Identity;
using Microsoft.EntityFrameworkCore;
using SubscriptionManager.Api.Contracts;
using SubscriptionManager.Core.Entities;
using SubscriptionManager.Core.Services;
using SubscriptionManager.Infrastructure.Identity;
using SubscriptionManager.Infrastructure.Persistence;

namespace SubscriptionManager.Api.Endpoints;

public static class SubscriptionEndpoints
{
    private static readonly HashSet<string> AllowedCategories =
        ["影音", "音樂", "雲端", "工具", "遊戲", "其他"];

    private static readonly HashSet<string> AllowedColors =
        ["forest", "sage", "amber", "sky", "crimson", "charcoal"];

    private static readonly DateOnly MinStartDate = new(2000, 1, 1);
    private static readonly DateOnly MaxStartDate = new(2100, 12, 31);
    private static readonly DateTimeOffset MinCreatedAt = new(2000, 1, 1, 0, 0, 0, TimeSpan.Zero);

    internal static string? ValidateStartDate(DateOnly startDate) =>
        startDate < MinStartDate || startDate > MaxStartDate
            ? "開始日期無效。"
            : null;

    internal static string? ValidateTimestampRange(DateTimeOffset timestamp, string fieldLabel = "建立時間") =>
        timestamp < MinCreatedAt || timestamp > DateTimeOffset.UtcNow.AddDays(1)
            ? $"{fieldLabel}超出有效範圍。"
            : null;

    public static void MapSubscriptionEndpoints(this IEndpointRouteBuilder app)
    {
        var group = app.MapGroup("/api/subscriptions").RequireAuthorization();

        group.MapGet("/", async (
            string? status,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            UserManager<ApplicationUser> userManager,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            await DemoDataSeeder.EnsureDailyResetIfNeededAsync(db, userManager, userId, ct);

            var today = DemoDataSeeder.GetTaipeiToday();
            var query = db.Subscriptions.Where(s => s.UserId == userId && !s.IsDeleted);

            if (!string.IsNullOrWhiteSpace(status) &&
                Enum.TryParse<SubscriptionStatus>(status, ignoreCase: true, out var parsedStatus))
            {
                query = query.Where(s => s.Status == parsedStatus);
            }

            var entities = await query.ToListAsync(ct);
            var dtos = entities
                .Select(s => ToDto(s, today))
                .OrderBy(d => d.NextBillingDate)
                .ThenBy(d => d.Name)
                .ToList();

            return Results.Ok(dtos);
        });

        group.MapGet("/summary", async (
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            UserManager<ApplicationUser> userManager,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            await DemoDataSeeder.EnsureDailyResetIfNeededAsync(db, userManager, userId, ct);

            var today = DemoDataSeeder.GetTaipeiToday();
            var active = await db.Subscriptions
                .Where(s => s.UserId == userId && !s.IsDeleted && s.Status == SubscriptionStatus.Active)
                .ToListAsync(ct);

            var monthlyTotal = SubscriptionCalculator.CalculateMonthlyTotal(active);
            var categoryTotals = SubscriptionCalculator.CalculateCategoryTotals(active)
                .Select(c => new CategoryTotalDto(c.Category, c.MonthlyAverage, c.Percentage))
                .ToList();
            var monthlySeries = SubscriptionCalculator.CalculateMonthlySeries(active, today)
                .Select(m => new MonthlySeriesPointDto(m.Month, m.MonthlyAverage))
                .ToList();
            var hasMixedCycles = SubscriptionCalculator.HasMixedCycles(active);
            decimal? monthOverMonthDelta = monthlySeries.Count >= 2
                ? monthlySeries[^1].MonthlyAverage - monthlySeries[^2].MonthlyAverage
                : null;

            var next = active
                .Select(s => new
                {
                    Sub = s,
                    NextDate = SubscriptionCalculator.CalculateNextBillingDate(
                        s.Cycle, s.BillingDay, s.BillingMonth, s.StartDate, today)
                })
                .OrderBy(x => x.NextDate)
                .ThenBy(x => x.Sub.Name)
                .FirstOrDefault();

            var nextDto = next is null
                ? null
                : new NextBillingDto(
                    next.Sub.Id,
                    next.Sub.Name,
                    next.Sub.Amount,
                    next.Sub.Currency,
                    next.NextDate,
                    next.NextDate.DayNumber - today.DayNumber);

            return Results.Ok(new SubscriptionSummaryDto(
                monthlyTotal,
                active.Count,
                nextDto,
                categoryTotals,
                monthlySeries,
                hasMixedCycles,
                monthOverMonthDelta));
        });

        group.MapGet("/{id:guid}", async (
            Guid id,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            UserManager<ApplicationUser> userManager,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            await DemoDataSeeder.EnsureDailyResetIfNeededAsync(db, userManager, userId, ct);

            var sub = await db.Subscriptions
                .FirstOrDefaultAsync(s => s.Id == id && s.UserId == userId && !s.IsDeleted, ct);
            if (sub is null)
            {
                return Results.NotFound();
            }

            return Results.Ok(ToDetailDto(sub, DemoDataSeeder.GetTaipeiToday()));
        });

        group.MapPost("/", async (
            CreateSubscriptionRequest request,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            UserManager<ApplicationUser> userManager,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            await DemoDataSeeder.EnsureDailyResetIfNeededAsync(db, userManager, userId, ct);

            var validationError = ValidateRequest(
                request.Name,
                request.Amount,
                request.Currency,
                request.Cycle,
                request.BillingDay,
                request.BillingMonth,
                request.Category,
                request.Notes,
                out var cycle,
                out var normalizedCurrency,
                out var normalizedNotes);

            if (validationError is not null)
            {
                return Results.BadRequest(new { message = validationError });
            }

            if (ValidateColor(request.Color, out var normalizedColor) is { } colorError)
            {
                return Results.BadRequest(new { message = colorError });
            }

            var today = SubscriptionCalculator.GetTaipeiToday();
            var startDate = request.StartDate ?? today;
            if (ValidateStartDate(startDate) is { } startDateError)
            {
                return Results.BadRequest(new { message = startDateError });
            }

            var now = DateTimeOffset.UtcNow;

            var entity = new Subscription
            {
                UserId = userId,
                Name = request.Name.Trim(),
                Amount = decimal.Round(request.Amount, 2, MidpointRounding.AwayFromZero),
                Currency = normalizedCurrency,
                Cycle = cycle,
                BillingDay = request.BillingDay,
                BillingMonth = cycle == SubscriptionCycle.Yearly ? request.BillingMonth : null,
                Category = request.Category.Trim(),
                Color = normalizedColor,
                Status = SubscriptionStatus.Active,
                RemindBeforeDays = Math.Clamp(request.RemindBeforeDays ?? 3, 0, 30),
                StartDate = startDate,
                Notes = normalizedNotes,
                CreatedAt = now,
                UpdatedAt = now
            };

            db.Subscriptions.Add(entity);
            await db.SaveChangesAsync(ct);

            return Results.Created($"/api/subscriptions/{entity.Id}", ToDto(entity, today));
        });

        group.MapPut("/{id:guid}", async (
            Guid id,
            UpdateSubscriptionRequest request,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            UserManager<ApplicationUser> userManager,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            await DemoDataSeeder.EnsureDailyResetIfNeededAsync(db, userManager, userId, ct);

            var sub = await db.Subscriptions
                .FirstOrDefaultAsync(s => s.Id == id && s.UserId == userId && !s.IsDeleted, ct);
            if (sub is null)
            {
                return Results.NotFound();
            }

            var validationError = ValidateRequest(
                request.Name,
                request.Amount,
                request.Currency,
                request.Cycle,
                request.BillingDay,
                request.BillingMonth,
                request.Category,
                request.Notes,
                out var cycle,
                out var normalizedCurrency,
                out var normalizedNotes);

            if (validationError is not null)
            {
                return Results.BadRequest(new { message = validationError });
            }

            if (ValidateColor(request.Color, out var normalizedColor) is { } colorError)
            {
                return Results.BadRequest(new { message = colorError });
            }

            sub.Name = request.Name.Trim();
            sub.Amount = decimal.Round(request.Amount, 2, MidpointRounding.AwayFromZero);
            sub.Currency = normalizedCurrency;
            sub.Cycle = cycle;
            sub.BillingDay = request.BillingDay;
            sub.BillingMonth = cycle == SubscriptionCycle.Yearly ? request.BillingMonth : null;
            sub.Category = request.Category.Trim();
            sub.Color = normalizedColor;
            sub.RemindBeforeDays = Math.Clamp(request.RemindBeforeDays ?? sub.RemindBeforeDays, 0, 30);
            sub.Notes = normalizedNotes;
            sub.UpdatedAt = DateTimeOffset.UtcNow;

            await db.SaveChangesAsync(ct);

            return Results.Ok(ToDto(sub, DemoDataSeeder.GetTaipeiToday()));
        });

        group.MapPost("/{id:guid}/cancel", async (
            Guid id,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            UserManager<ApplicationUser> userManager,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            await DemoDataSeeder.EnsureDailyResetIfNeededAsync(db, userManager, userId, ct);

            var sub = await db.Subscriptions
                .FirstOrDefaultAsync(s => s.Id == id && s.UserId == userId && !s.IsDeleted, ct);
            if (sub is null)
            {
                return Results.NotFound();
            }

            sub.Status = SubscriptionStatus.Cancelled;
            sub.UpdatedAt = DateTimeOffset.UtcNow;
            await db.SaveChangesAsync(ct);

            return Results.Ok(ToDto(sub, DemoDataSeeder.GetTaipeiToday()));
        });

        group.MapPost("/{id:guid}/reactivate", async (
            Guid id,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            UserManager<ApplicationUser> userManager,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            await DemoDataSeeder.EnsureDailyResetIfNeededAsync(db, userManager, userId, ct);

            var sub = await db.Subscriptions
                .FirstOrDefaultAsync(s => s.Id == id && s.UserId == userId && !s.IsDeleted, ct);
            if (sub is null)
            {
                return Results.NotFound();
            }

            sub.Status = SubscriptionStatus.Active;
            sub.UpdatedAt = DateTimeOffset.UtcNow;
            await db.SaveChangesAsync(ct);

            return Results.Ok(ToDto(sub, DemoDataSeeder.GetTaipeiToday()));
        });

        group.MapPost("/{id:guid}/check-in", async (
            Guid id,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            UserManager<ApplicationUser> userManager,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            await DemoDataSeeder.EnsureDailyResetIfNeededAsync(db, userManager, userId, ct);

            var sub = await db.Subscriptions
                .FirstOrDefaultAsync(s => s.Id == id && s.UserId == userId && !s.IsDeleted, ct);
            if (sub is null)
            {
                return Results.NotFound();
            }

            var today = DemoDataSeeder.GetTaipeiToday();
            sub.LastUsedDate = today;
            sub.UpdatedAt = DateTimeOffset.UtcNow;
            await db.SaveChangesAsync(ct);

            return Results.Ok(ToDetailDto(sub, today));
        });

        group.MapDelete("/{id:guid}", async (
            Guid id,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            UserManager<ApplicationUser> userManager,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            await DemoDataSeeder.EnsureDailyResetIfNeededAsync(db, userManager, userId, ct);

            var sub = await db.Subscriptions
                .FirstOrDefaultAsync(s => s.Id == id && s.UserId == userId && !s.IsDeleted, ct);
            if (sub is null)
            {
                return Results.NotFound();
            }

            sub.IsDeleted = true;
            sub.UpdatedAt = DateTimeOffset.UtcNow;
            await db.SaveChangesAsync(ct);

            return Results.NoContent();
        });

        group.MapGet("/export", async (
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            UserManager<ApplicationUser> userManager,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            await DemoDataSeeder.EnsureDailyResetIfNeededAsync(db, userManager, userId, ct);

            var items = await db.Subscriptions
                .Where(s => s.UserId == userId && !s.IsDeleted)
                .OrderBy(s => s.CreatedAt)
                .Select(s => new ExportedSubscriptionDto(
                    s.Name,
                    s.Amount,
                    s.Currency,
                    s.Cycle.ToString().ToLowerInvariant(),
                    s.BillingDay,
                    s.BillingMonth,
                    s.Category,
                    s.Status.ToString().ToLowerInvariant(),
                    s.RemindBeforeDays,
                    s.StartDate,
                    s.LastUsedDate,
                    s.Notes,
                    s.CreatedAt,
                    s.UpdatedAt,
                    s.Color))
                .ToListAsync(ct);

            return Results.Ok(new SubscriptionExportDto(1, DateTimeOffset.UtcNow, items));
        });

        group.MapPost("/import", async (
            ImportSubscriptionsRequest request,
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            UserManager<ApplicationUser> userManager,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            if (request.Subscriptions is null)
            {
                return Results.BadRequest(new { message = "匯入格式錯誤，缺少 subscriptions 清單。" });
            }

            if (request.Subscriptions.Count > 200)
            {
                return Results.BadRequest(new { message = "單次最多匯入 200 筆訂閱。" });
            }

            await DemoDataSeeder.EnsureDailyResetIfNeededAsync(db, userManager, userId, ct);

            var today = SubscriptionCalculator.GetTaipeiToday();
            var now = DateTimeOffset.UtcNow;
            var prepared = new List<Subscription>(request.Subscriptions.Count);

            foreach (var item in request.Subscriptions)
            {
                if (item is null)
                {
                    return Results.BadRequest(new { message = "匯入清單含有空白項目。" });
                }

                var validationError = ValidateRequest(
                    item.Name,
                    item.Amount,
                    item.Currency,
                    item.Cycle,
                    item.BillingDay,
                    item.BillingMonth,
                    item.Category,
                    item.Notes,
                    out var cycle,
                    out var normalizedCurrency,
                    out var normalizedNotes);

                if (validationError is not null)
                {
                    return Results.BadRequest(new { message = $"匯入項目「{item.Name}」無效：{validationError}" });
                }

                if (ValidateColor(item.Color, out var normalizedColor) is { } colorError)
                {
                    return Results.BadRequest(new { message = $"匯入項目「{item.Name}」無效：{colorError}" });
                }

                var normalizedStatus = item.Status?.Trim().ToLowerInvariant();
                SubscriptionStatus status;
                switch (normalizedStatus)
                {
                    case null:
                    case "":
                    case "active":
                        status = SubscriptionStatus.Active;
                        break;
                    case "cancelled":
                        status = SubscriptionStatus.Cancelled;
                        break;
                    default:
                        return Results.BadRequest(new { message = $"匯入項目「{item.Name}」狀態無效。" });
                }

                var startDate = item.StartDate ?? today;
                if (ValidateStartDate(startDate) is { } startDateError)
                {
                    return Results.BadRequest(new { message = $"匯入項目「{item.Name}」無效：{startDateError}" });
                }

                if (item.CreatedAt is { } createdAt && ValidateTimestampRange(createdAt, "建立時間") is { } createdAtError)
                {
                    return Results.BadRequest(new { message = $"匯入項目「{item.Name}」無效：{createdAtError}" });
                }

                if (item.UpdatedAt is { } updatedAt && ValidateTimestampRange(updatedAt, "更新時間") is { } updatedAtError)
                {
                    return Results.BadRequest(new { message = $"匯入項目「{item.Name}」無效：{updatedAtError}" });
                }

                if (item.CreatedAt is { } c && item.UpdatedAt is { } u && u < c)
                {
                    return Results.BadRequest(new { message = $"匯入項目「{item.Name}」無效：更新時間不可早於建立時間。" });
                }

                prepared.Add(new Subscription
                {
                    UserId = userId,
                    Name = item.Name.Trim(),
                    Amount = decimal.Round(item.Amount, 2, MidpointRounding.AwayFromZero),
                    Currency = normalizedCurrency,
                    Cycle = cycle,
                    BillingDay = item.BillingDay,
                    BillingMonth = cycle == SubscriptionCycle.Yearly ? item.BillingMonth : null,
                    Category = item.Category.Trim(),
                    Color = normalizedColor,
                    Status = status,
                    RemindBeforeDays = Math.Clamp(item.RemindBeforeDays, 0, 30),
                    StartDate = startDate,
                    LastUsedDate = item.LastUsedDate,
                    Notes = normalizedNotes,
                    CreatedAt = item.CreatedAt ?? now,
                    UpdatedAt = item.UpdatedAt ?? item.CreatedAt ?? now
                });
            }

            if (prepared.Count > 0)
            {
                db.Subscriptions.AddRange(prepared);
                await db.SaveChangesAsync(ct);
            }

            var totalCount = await db.Subscriptions
                .CountAsync(s => s.UserId == userId && !s.IsDeleted, ct);

            return Results.Ok(new ImportSubscriptionsResultDto(
                prepared.Count,
                0,
                totalCount));
        });

        group.MapGet("/reminders", async (
            ClaimsPrincipal principal,
            ApplicationDbContext db,
            UserManager<ApplicationUser> userManager,
            CancellationToken ct) =>
        {
            if (!TryGetUserId(principal, out var userId))
            {
                return Results.Unauthorized();
            }

            await DemoDataSeeder.EnsureDailyResetIfNeededAsync(db, userManager, userId, ct);

            var today = SubscriptionCalculator.GetTaipeiToday();
            var active = await db.Subscriptions
                .Where(s => s.UserId == userId && !s.IsDeleted && s.Status == SubscriptionStatus.Active)
                .ToListAsync(ct);

            var reminders = active
                .Select(s =>
                {
                    var nextDate = SubscriptionCalculator.CalculateNextBillingDate(
                        s.Cycle, s.BillingDay, s.BillingMonth, s.StartDate, today);
                    var daysUntil = nextDate.DayNumber - today.DayNumber;
                    return new ReminderItemDto(
                        s.Id,
                        s.Name,
                        s.Amount,
                        s.Currency,
                        nextDate,
                        daysUntil,
                        s.RemindBeforeDays);
                })
                .Where(r => r.DaysUntilBilling >= 0 && r.DaysUntilBilling <= r.RemindBeforeDays)
                .OrderBy(r => r.DaysUntilBilling)
                .ThenBy(r => r.Name)
                .ToList();

            return Results.Ok(reminders);
        });
    }

    private static bool TryGetUserId(ClaimsPrincipal principal, out Guid userId)
    {
        var idClaim = principal.FindFirstValue(ClaimTypes.NameIdentifier);
        return Guid.TryParse(idClaim, out userId);
    }

    internal static string? ValidateRequest(
        string? name,
        decimal amount,
        string? currencyInput,
        string? cycleInput,
        int billingDay,
        int? billingMonth,
        string? category,
        string? notesInput,
        out SubscriptionCycle cycle,
        out string normalizedCurrency,
        out string? normalizedNotes)
    {
        cycle = SubscriptionCycle.Monthly;
        normalizedCurrency = "TWD";
        normalizedNotes = string.IsNullOrWhiteSpace(notesInput) ? null : notesInput.Trim();

        if (normalizedNotes is not null && normalizedNotes.Length > 200)
        {
            return "備註最多 200 字。";
        }

        if (string.IsNullOrWhiteSpace(name))
        {
            return "請輸入服務名稱。";
        }

        if (name.Trim().Length > 120)
        {
            return "服務名稱最多 120 字。";
        }

        if (amount <= 0 || amount > 999_999_999.99m)
        {
            return "金額必須介於 0.01 到 999,999,999.99 之間。";
        }

        if (!string.IsNullOrWhiteSpace(currencyInput))
        {
            var trimmedCurrency = currencyInput.Trim().ToUpperInvariant();
            if (trimmedCurrency.Length != 3 || !trimmedCurrency.All(char.IsAsciiLetter))
            {
                return "幣別必須為 3 碼英文字母（例如 TWD）。";
            }
            normalizedCurrency = trimmedCurrency;
        }

        var normalizedCycle = cycleInput?.Trim().ToLowerInvariant();
        switch (normalizedCycle)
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
                return "扣款週期必須為 monthly、quarterly 或 yearly。";
        }

        if (billingDay is < 1 or > 31)
        {
            return "扣款日必須介於 1 到 31 之間。";
        }

        if (cycle == SubscriptionCycle.Yearly && billingMonth is not (>= 1 and <= 12))
        {
            return "年繳訂閱必須指定 1 到 12 的扣款月份。";
        }

        if (string.IsNullOrWhiteSpace(category) || !AllowedCategories.Contains(category.Trim()))
        {
            return "請選擇有效的分類。";
        }

        return null;
    }

    internal static string? ValidateColor(string? colorInput, out string? normalizedColor)
    {
        if (string.IsNullOrWhiteSpace(colorInput) ||
            colorInput.Trim().Equals("default", StringComparison.OrdinalIgnoreCase))
        {
            normalizedColor = null;
            return null;
        }

        var trimmed = colorInput.Trim().ToLowerInvariant();
        if (!AllowedColors.Contains(trimmed))
        {
            normalizedColor = null;
            return "無效的圖示顏色。";
        }

        normalizedColor = trimmed;
        return null;
    }

    private static SubscriptionDto ToDto(Subscription s, DateOnly today)
    {
        var nextDate = SubscriptionCalculator.CalculateNextBillingDate(
            s.Cycle, s.BillingDay, s.BillingMonth, s.StartDate, today);

        return new SubscriptionDto(
            s.Id,
            s.Name,
            s.Amount,
            s.Currency,
            s.Cycle.ToString().ToLowerInvariant(),
            s.BillingDay,
            s.BillingMonth,
            s.Category,
            s.Status.ToString().ToLowerInvariant(),
            s.RemindBeforeDays,
            s.StartDate,
            s.LastUsedDate,
            SubscriptionCalculator.ToMonthlyEquivalent(s.Amount, s.Cycle),
            nextDate,
            nextDate.DayNumber - today.DayNumber,
            SubscriptionCalculator.ToYearlySavings(s.Amount, s.Cycle),
            s.Color);
    }

    private static SubscriptionDetailDto ToDetailDto(Subscription s, DateOnly today)
    {
        var nextDate = SubscriptionCalculator.CalculateNextBillingDate(
            s.Cycle, s.BillingDay, s.BillingMonth, s.StartDate, today);
        var billingCount = SubscriptionCalculator.EstimateBillingCount(s.Cycle, s.StartDate, today);
        var estimatedPaid = decimal.Round(s.Amount * billingCount, 2, MidpointRounding.AwayFromZero);
        int? daysSinceLastUsed = s.LastUsedDate.HasValue
            ? Math.Max(0, today.DayNumber - s.LastUsedDate.Value.DayNumber)
            : null;

        return new SubscriptionDetailDto(
            s.Id,
            s.Name,
            s.Amount,
            s.Currency,
            s.Cycle.ToString().ToLowerInvariant(),
            s.BillingDay,
            s.BillingMonth,
            s.Category,
            s.Status.ToString().ToLowerInvariant(),
            s.RemindBeforeDays,
            s.StartDate,
            s.LastUsedDate,
            s.Notes,
            SubscriptionCalculator.ToMonthlyEquivalent(s.Amount, s.Cycle),
            nextDate,
            nextDate.DayNumber - today.DayNumber,
            SubscriptionCalculator.ToYearlySavings(s.Amount, s.Cycle),
            estimatedPaid,
            daysSinceLastUsed,
            s.Color);
    }
}

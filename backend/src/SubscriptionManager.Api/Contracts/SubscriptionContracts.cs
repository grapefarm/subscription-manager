namespace SubscriptionManager.Api.Contracts;

public sealed record CreateSubscriptionRequest(
    string Name,
    decimal Amount,
    string? Currency,
    string Cycle,
    int BillingDay,
    int? BillingMonth,
    string Category,
    int? RemindBeforeDays,
    DateOnly? StartDate,
    string? Notes = null,
    string? Color = null);

public sealed record UpdateSubscriptionRequest(
    string Name,
    decimal Amount,
    string? Currency,
    string Cycle,
    int BillingDay,
    int? BillingMonth,
    string Category,
    int? RemindBeforeDays,
    string? Notes = null,
    string? Color = null);

public sealed record NextBillingDto(
    Guid Id,
    string Name,
    decimal Amount,
    string Currency,
    DateOnly NextBillingDate,
    int DaysUntilBilling);

public sealed record CategoryTotalDto(
    string Category,
    decimal MonthlyAverage,
    decimal Percentage);

public sealed record MonthlySeriesPointDto(
    string Month,
    decimal MonthlyAverage);

public sealed record SubscriptionSummaryDto(
    decimal MonthlyTotal,
    int ActiveCount,
    NextBillingDto? NextBilling,
    IReadOnlyList<CategoryTotalDto> CategoryTotals,
    IReadOnlyList<MonthlySeriesPointDto> MonthlySeries,
    bool HasMixedCycles,
    decimal? MonthOverMonthDelta);

public sealed record SubscriptionDetailDto(
    Guid Id,
    string Name,
    decimal Amount,
    string Currency,
    string Cycle,
    int BillingDay,
    int? BillingMonth,
    string Category,
    string Status,
    int RemindBeforeDays,
    DateOnly StartDate,
    DateOnly? LastUsedDate,
    string? Notes,
    decimal MonthlyAverage,
    DateOnly NextBillingDate,
    int DaysUntilBilling,
    decimal YearlySavings,
    decimal EstimatedTotalPaid,
    int? DaysSinceLastUsed,
    string? Color = null);

public sealed record ExportedSubscriptionDto(
    string Name,
    decimal Amount,
    string Currency,
    string Cycle,
    int BillingDay,
    int? BillingMonth,
    string Category,
    string Status,
    int RemindBeforeDays,
    DateOnly? StartDate,
    DateOnly? LastUsedDate,
    string? Notes,
    DateTimeOffset? CreatedAt = null,
    DateTimeOffset? UpdatedAt = null,
    string? Color = null);

public sealed record SubscriptionExportDto(
    int Version,
    DateTimeOffset ExportedAt,
    IReadOnlyList<ExportedSubscriptionDto> Subscriptions);

public sealed record ImportSubscriptionsRequest(
    IReadOnlyList<ExportedSubscriptionDto> Subscriptions);

public sealed record ImportSubscriptionsResultDto(
    int ImportedCount,
    int SkippedCount,
    int TotalCount);

public sealed record ReminderItemDto(
    Guid Id,
    string Name,
    decimal Amount,
    string Currency,
    DateOnly NextBillingDate,
    int DaysUntilBilling,
    int RemindBeforeDays);

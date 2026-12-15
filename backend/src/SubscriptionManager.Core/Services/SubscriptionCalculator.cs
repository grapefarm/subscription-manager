using SubscriptionManager.Core.Entities;

namespace SubscriptionManager.Core.Services;

public static class SubscriptionCalculator
{
    public static DateOnly GetTaipeiToday() =>
        DateOnly.FromDateTime(DateTime.UtcNow.AddHours(8));

    public static decimal ToMonthlyEquivalent(decimal amount, SubscriptionCycle cycle) =>
        cycle switch
        {
            SubscriptionCycle.Monthly => decimal.Round(amount, 2, MidpointRounding.AwayFromZero),
            SubscriptionCycle.Quarterly => decimal.Round(amount / 3m, 2, MidpointRounding.AwayFromZero),
            SubscriptionCycle.Yearly => decimal.Round(amount / 12m, 2, MidpointRounding.AwayFromZero),
            _ => throw new ArgumentOutOfRangeException(nameof(cycle), cycle, null)
        };

    public static decimal ToYearlySavings(decimal amount, SubscriptionCycle cycle) =>
        cycle switch
        {
            SubscriptionCycle.Monthly => decimal.Round(amount * 12m, 2, MidpointRounding.AwayFromZero),
            SubscriptionCycle.Quarterly => decimal.Round(amount * 4m, 2, MidpointRounding.AwayFromZero),
            SubscriptionCycle.Yearly => decimal.Round(amount, 2, MidpointRounding.AwayFromZero),
            _ => throw new ArgumentOutOfRangeException(nameof(cycle), cycle, null)
        };

    public static DateOnly ClampDate(int year, int month, int billingDay)
    {
        var day = Math.Clamp(billingDay, 1, DateTime.DaysInMonth(year, month));
        return new DateOnly(year, month, day);
    }

    public static DateOnly CalculateNextBillingDate(
        SubscriptionCycle cycle,
        int billingDay,
        int? billingMonth,
        DateOnly startDate,
        DateOnly asOfDate)
    {
        var effectiveAsOf = asOfDate < startDate ? startDate : asOfDate;

        return cycle switch
        {
            SubscriptionCycle.Monthly => CalculateMonthlyNext(billingDay, effectiveAsOf),
            SubscriptionCycle.Quarterly => CalculateQuarterlyNext(billingDay, startDate, effectiveAsOf),
            SubscriptionCycle.Yearly => CalculateYearlyNext(billingDay, billingMonth ?? startDate.Month, effectiveAsOf),
            _ => throw new ArgumentOutOfRangeException(nameof(cycle), cycle, null)
        };
    }

    private static DateOnly CalculateMonthlyNext(int billingDay, DateOnly asOfDate)
    {
        var candidate = ClampDate(asOfDate.Year, asOfDate.Month, billingDay);
        if (candidate >= asOfDate)
        {
            return candidate;
        }

        var nextMonth = new DateOnly(asOfDate.Year, asOfDate.Month, 1).AddMonths(1);
        return ClampDate(nextMonth.Year, nextMonth.Month, billingDay);
    }

    private static DateOnly CalculateQuarterlyNext(int billingDay, DateOnly startDate, DateOnly asOfDate)
    {
        var anchor = new DateOnly(startDate.Year, startDate.Month, 1);
        var candidate = ClampDate(anchor.Year, anchor.Month, billingDay);

        while (candidate < asOfDate)
        {
            anchor = anchor.AddMonths(3);
            candidate = ClampDate(anchor.Year, anchor.Month, billingDay);
        }

        return candidate;
    }

    private static DateOnly CalculateYearlyNext(int billingDay, int billingMonth, DateOnly asOfDate)
    {
        var month = Math.Clamp(billingMonth, 1, 12);
        var candidate = ClampDate(asOfDate.Year, month, billingDay);
        if (candidate >= asOfDate)
        {
            return candidate;
        }

        return ClampDate(asOfDate.Year + 1, month, billingDay);
    }

    private static bool IsTwd(Subscription s) =>
        string.Equals(s.Currency?.Trim(), "TWD", StringComparison.OrdinalIgnoreCase);

    public static decimal CalculateMonthlyTotal(IEnumerable<Subscription> subscriptions) =>
        subscriptions
            .Where(s => !s.IsDeleted && s.Status == SubscriptionStatus.Active && IsTwd(s))
            .Sum(s => ToMonthlyEquivalent(s.Amount, s.Cycle));

    public static IReadOnlyList<(string Category, decimal MonthlyAverage, decimal Percentage)> CalculateCategoryTotals(
        IEnumerable<Subscription> subscriptions)
    {
        var active = subscriptions
            .Where(s => !s.IsDeleted && s.Status == SubscriptionStatus.Active && IsTwd(s))
            .ToList();

        var total = active.Sum(s => ToMonthlyEquivalent(s.Amount, s.Cycle));

        return active
            .GroupBy(s => s.Category)
            .Select(group =>
            {
                var sum = group.Sum(s => ToMonthlyEquivalent(s.Amount, s.Cycle));
                var percentage = total > 0m
                    ? decimal.Round((sum / total) * 100m, 1, MidpointRounding.AwayFromZero)
                    : 0m;
                return (Category: group.Key, MonthlyAverage: sum, Percentage: percentage);
            })
            .OrderByDescending(x => x.MonthlyAverage)
            .ThenBy(x => x.Category, StringComparer.Ordinal)
            .ToList();
    }

    public static IReadOnlyList<(string Month, decimal MonthlyAverage)> CalculateMonthlySeries(
        IEnumerable<Subscription> subscriptions,
        DateOnly today)
    {
        var active = subscriptions
            .Where(s => !s.IsDeleted && s.Status == SubscriptionStatus.Active && IsTwd(s))
            .ToList();

        if (active.Count == 0)
        {
            return [];
        }

        var taipeiOffset = TimeSpan.FromHours(8);
        var createdMonths = active
            .Select(s =>
            {
                var local = s.CreatedAt.ToOffset(taipeiOffset);
                return new DateOnly(local.Year, local.Month, 1);
            })
            .ToList();

        var startMonth = createdMonths.Min();
        var currentMonth = new DateOnly(today.Year, today.Month, 1);
        if (startMonth > currentMonth)
        {
            startMonth = currentMonth;
        }

        var series = new List<(string Month, decimal MonthlyAverage)>();
        for (var cursor = startMonth; cursor <= currentMonth; cursor = cursor.AddMonths(1))
        {
            var monthSum = active
                .Where(s =>
                {
                    var local = s.CreatedAt.ToOffset(taipeiOffset);
                    return new DateOnly(local.Year, local.Month, 1) <= cursor;
                })
                .Sum(s => ToMonthlyEquivalent(s.Amount, s.Cycle));

            series.Add((cursor.ToString("yyyy-MM"), monthSum));
        }

        return series;
    }

    public static bool HasMixedCycles(IEnumerable<Subscription> subscriptions)
    {
        var active = subscriptions
            .Where(s => !s.IsDeleted && s.Status == SubscriptionStatus.Active)
            .ToList();

        return active.Count >= 2 && active.Select(s => s.Cycle).Distinct().Count() >= 2;
    }

    public static int EstimateBillingCount(
        SubscriptionCycle cycle,
        DateOnly startDate,
        DateOnly asOfDate)
    {
        if (startDate > asOfDate)
        {
            return 0;
        }

        var monthsDiff = ((asOfDate.Year - startDate.Year) * 12) + (asOfDate.Month - startDate.Month);
        if (asOfDate.Day < startDate.Day)
        {
            monthsDiff = Math.Max(0, monthsDiff - 1);
        }

        var step = cycle switch
        {
            SubscriptionCycle.Monthly => 1,
            SubscriptionCycle.Quarterly => 3,
            SubscriptionCycle.Yearly => 12,
            _ => 1
        };

        return (monthsDiff / step) + 1;
    }
}

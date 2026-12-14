using SubscriptionManager.Core.Entities;
using SubscriptionManager.Core.Services;

namespace SubscriptionManager.UnitTests;

public class SubscriptionCalculatorTests
{
    [Fact]
    public void ToMonthlyEquivalent_ConvertsMonthlyQuarterlyYearlyCorrectly()
    {
        Assert.Equal(390.00m, SubscriptionCalculator.ToMonthlyEquivalent(390.00m, SubscriptionCycle.Monthly));
        Assert.Equal(100.00m, SubscriptionCalculator.ToMonthlyEquivalent(300.00m, SubscriptionCycle.Quarterly));
        Assert.Equal(25.00m, SubscriptionCalculator.ToMonthlyEquivalent(300.00m, SubscriptionCycle.Yearly));
    }

    [Fact]
    public void CalculateNextBillingDate_ClampsDay31ToFebLastDay_NonLeapAndLeapYear()
    {
        var nonLeap = SubscriptionCalculator.CalculateNextBillingDate(
            SubscriptionCycle.Monthly,
            billingDay: 31,
            billingMonth: null,
            startDate: new DateOnly(2025, 1, 31),
            asOfDate: new DateOnly(2025, 2, 1));

        Assert.Equal(new DateOnly(2025, 2, 28), nonLeap);

        var leap = SubscriptionCalculator.CalculateNextBillingDate(
            SubscriptionCycle.Monthly,
            billingDay: 31,
            billingMonth: null,
            startDate: new DateOnly(2024, 1, 31),
            asOfDate: new DateOnly(2024, 2, 1));

        Assert.Equal(new DateOnly(2024, 2, 29), leap);
    }

    [Fact]
    public void CalculateNextBillingDate_YearlyRespectsBillingMonthAndClampsFeb29()
    {
        var next = SubscriptionCalculator.CalculateNextBillingDate(
            SubscriptionCycle.Yearly,
            billingDay: 29,
            billingMonth: 2,
            startDate: new DateOnly(2024, 2, 29),
            asOfDate: new DateOnly(2025, 2, 1));

        Assert.Equal(new DateOnly(2025, 2, 28), next);
    }

    [Fact]
    public void CalculateNextBillingDate_QuarterlyAnchorsOnStartDate()
    {
        var next = SubscriptionCalculator.CalculateNextBillingDate(
            SubscriptionCycle.Quarterly,
            billingDay: 31,
            billingMonth: null,
            startDate: new DateOnly(2025, 1, 31),
            asOfDate: new DateOnly(2025, 4, 1));

        Assert.Equal(new DateOnly(2025, 4, 30), next);
    }

    [Fact]
    public void CalculateMonthlyTotal_ExcludesCancelledAndDeletedSubscriptions()
    {
        var list = new[]
        {
            new Subscription { Amount = 390.00m, Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active },
            new Subscription { Amount = 149.00m, Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active },
            new Subscription { Amount = 300.00m, Cycle = SubscriptionCycle.Yearly, Status = SubscriptionStatus.Active },
            new Subscription { Amount = 650.00m, Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Cancelled },
            new Subscription { Amount = 199.00m, Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active, IsDeleted = true }
        };

        var total = SubscriptionCalculator.CalculateMonthlyTotal(list);

        Assert.Equal(564.00m, total);
    }

    [Fact]
    public void CalculateCategoryTotals_ComputesExactDecimalSumsAndPercentages_ExcludingCancelled()
    {
        var list = new[]
        {
            new Subscription { Name = "Netflix", Category = "影音", Amount = 390.00m, Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active },
            new Subscription { Name = "YouTube", Category = "影音", Amount = 199.00m, Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active },
            new Subscription { Name = "Spotify", Category = "音樂", Amount = 149.00m, Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active },
            new Subscription { Name = "ChatGPT", Category = "工具", Amount = 650.00m, Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active },
            new Subscription { Name = "iCloud+", Category = "雲端", Amount = 300.00m, Cycle = SubscriptionCycle.Yearly, Status = SubscriptionStatus.Active },
            new Subscription { Name = "CancelledGame", Category = "遊戲", Amount = 500.00m, Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Cancelled }
        };

        var categories = SubscriptionCalculator.CalculateCategoryTotals(list);

        Assert.Equal(4, categories.Count);
        Assert.Equal(("工具", 650.00m, 46.0m), categories[0]);
        Assert.Equal(("影音", 589.00m, 41.7m), categories[1]);
        Assert.Equal(("音樂", 149.00m, 10.5m), categories[2]);
        Assert.Equal(("雲端", 25.00m, 1.8m), categories[3]);
    }

    [Fact]
    public void CalculateMonthlySeries_ReturnsSingleMonthWhenAllCreatedInCurrentMonth_AndMultipleWhenSpanningMonths()
    {
        var today = new DateOnly(2026, 12, 14);
        var currentMonthOnly = new[]
        {
            new Subscription { Amount = 390.00m, Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active, CreatedAt = new DateTimeOffset(2026, 12, 11, 12, 0, 0, TimeSpan.FromHours(8)) },
            new Subscription { Amount = 300.00m, Cycle = SubscriptionCycle.Yearly, Status = SubscriptionStatus.Active, CreatedAt = new DateTimeOffset(2026, 12, 11, 12, 0, 0, TimeSpan.FromHours(8)) }
        };

        var singleSeries = SubscriptionCalculator.CalculateMonthlySeries(currentMonthOnly, today);
        Assert.Single(singleSeries);
        Assert.Equal(("2026-12", 415.00m), singleSeries[0]);

        var multiMonth = new[]
        {
            new Subscription { Amount = 390.00m, Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active, CreatedAt = new DateTimeOffset(2026, 11, 10, 12, 0, 0, TimeSpan.FromHours(8)) },
            new Subscription { Amount = 300.00m, Cycle = SubscriptionCycle.Yearly, Status = SubscriptionStatus.Active, CreatedAt = new DateTimeOffset(2026, 12, 11, 12, 0, 0, TimeSpan.FromHours(8)) }
        };

        var multiSeries = SubscriptionCalculator.CalculateMonthlySeries(multiMonth, today);
        Assert.Equal(2, multiSeries.Count);
        Assert.Equal(("2026-11", 390.00m), multiSeries[0]);
        Assert.Equal(("2026-12", 415.00m), multiSeries[1]);
        Assert.Equal(25.00m, multiSeries[^1].MonthlyAverage - multiSeries[^2].MonthlyAverage);
    }

    [Fact]
    public void HasMixedCycles_ReturnsTrueOnlyForTwoOrMoreDistinctActiveCycles()
    {
        var sameCycle = new[]
        {
            new Subscription { Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active },
            new Subscription { Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active }
        };
        Assert.False(SubscriptionCalculator.HasMixedCycles(sameCycle));

        var mixedWithCancelled = new[]
        {
            new Subscription { Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active },
            new Subscription { Cycle = SubscriptionCycle.Yearly, Status = SubscriptionStatus.Cancelled }
        };
        Assert.False(SubscriptionCalculator.HasMixedCycles(mixedWithCancelled));

        var mixedActive = new[]
        {
            new Subscription { Cycle = SubscriptionCycle.Monthly, Status = SubscriptionStatus.Active },
            new Subscription { Cycle = SubscriptionCycle.Yearly, Status = SubscriptionStatus.Active }
        };
        Assert.True(SubscriptionCalculator.HasMixedCycles(mixedActive));
    }
}

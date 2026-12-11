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
}

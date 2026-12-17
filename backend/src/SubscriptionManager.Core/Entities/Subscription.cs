namespace SubscriptionManager.Core.Entities;

public enum SubscriptionCycle
{
    Monthly,
    Quarterly,
    Yearly
}

public enum SubscriptionStatus
{
    Active,
    Cancelled
}

public sealed class Subscription
{
    public Guid Id { get; set; } = Guid.NewGuid();
    public Guid UserId { get; set; }
    public string Name { get; set; } = string.Empty;
    public decimal Amount { get; set; }
    public string Currency { get; set; } = "TWD";
    public SubscriptionCycle Cycle { get; set; } = SubscriptionCycle.Monthly;
    public int BillingDay { get; set; }
    public int? BillingMonth { get; set; }
    public string Category { get; set; } = "其他";
    public string? Color { get; set; }
    public SubscriptionStatus Status { get; set; } = SubscriptionStatus.Active;
    public int RemindBeforeDays { get; set; } = 3;
    public DateOnly StartDate { get; set; }
    public DateOnly? LastUsedDate { get; set; }
    public string? Notes { get; set; }
    public string Source { get; set; } = "manual";
    public string? GmailMessageId { get; set; }
    public DateTimeOffset CreatedAt { get; set; } = DateTimeOffset.UtcNow;
    public DateTimeOffset UpdatedAt { get; set; } = DateTimeOffset.UtcNow;
    public bool IsDeleted { get; set; }
}

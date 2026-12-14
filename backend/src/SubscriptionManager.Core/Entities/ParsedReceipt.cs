namespace SubscriptionManager.Core.Entities;

public enum ParsedReceiptStatus
{
    Pending,
    Confirmed,
    Dismissed,
    Unknown
}

public sealed class ParsedReceipt
{
    public Guid Id { get; set; } = Guid.NewGuid();
    public Guid UserId { get; set; }
    public string Provider { get; set; } = string.Empty;
    public string ItemName { get; set; } = string.Empty;
    public decimal Amount { get; set; }
    public string Currency { get; set; } = "TWD";
    public DateOnly BillingDate { get; set; }
    public DateOnly? NextBillingDate { get; set; }
    public string GmailMessageId { get; set; } = string.Empty;
    public string RawSnippet { get; set; } = string.Empty;
    public SubscriptionCycle Cycle { get; set; } = SubscriptionCycle.Monthly;
    public string Category { get; set; } = "其他";
    public ParsedReceiptStatus Status { get; set; } = ParsedReceiptStatus.Pending;
    public DateTimeOffset CreatedAt { get; set; } = DateTimeOffset.UtcNow;
}

namespace SubscriptionManager.Api.Contracts;

public sealed record ParsedReceiptDto(
    Guid Id,
    string Provider,
    string ItemName,
    decimal Amount,
    string Currency,
    DateOnly BillingDate,
    DateOnly? NextBillingDate,
    string GmailMessageId,
    string RawSnippet,
    string Status,
    DateTimeOffset CreatedAt);

public sealed record ConfirmReceiptRequest(
    string? Category = null,
    string? Cycle = null);

public sealed record ConfirmReceiptResponse(
    ParsedReceiptDto Receipt,
    SubscriptionDto Subscription,
    bool MergedWithExisting);

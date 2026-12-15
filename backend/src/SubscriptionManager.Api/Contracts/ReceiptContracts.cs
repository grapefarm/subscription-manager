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
    string Cycle,
    string Category,
    string Status,
    DateTimeOffset CreatedAt,
    Guid? MatchedSubscriptionId = null,
    decimal? MatchedExistingAmount = null,
    string? MatchedDifferentCurrency = null);

public sealed record ConfirmReceiptRequest(
    string? Category = null,
    string? Cycle = null);

public sealed record ConfirmReceiptResponse(
    ParsedReceiptDto Receipt,
    SubscriptionDto Subscription,
    bool MergedWithExisting);

namespace SubscriptionManager.Api.Contracts;

public sealed record GmailStatusResponse(
    bool IsDemo,
    bool Connected,
    string Status,
    DateTimeOffset? LastScannedAt,
    string? LastErrorCode);

public sealed record StartGmailOAuthRequest(string RedirectUri);

public sealed record StartGmailOAuthResponse(string AuthorizationUrl);

public sealed record CompleteGmailOAuthRequest(string Code, string State, string RedirectUri);

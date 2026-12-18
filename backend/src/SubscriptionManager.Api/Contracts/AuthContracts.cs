namespace SubscriptionManager.Api.Contracts;

public sealed record RegisterRequest(string Email, string Password);

public sealed record LoginRequest(string Email, string Password);

public sealed record RefreshRequest(string RefreshToken);

public sealed record AuthUserDto(Guid Id, string Email);

public sealed record AuthResponse(
    string AccessToken,
    string RefreshToken,
    DateTimeOffset ExpiresAt,
    AuthUserDto User);

public sealed record SubscriptionDto(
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
    decimal MonthlyAverage,
    DateOnly NextBillingDate,
    int DaysUntilBilling,
    decimal YearlySavings,
    string? Color = null);

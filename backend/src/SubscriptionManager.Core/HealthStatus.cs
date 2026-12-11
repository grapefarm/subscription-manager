namespace SubscriptionManager.Core;

public sealed record HealthStatus(string Status, string Service, DateTimeOffset Timestamp)
{
    public static HealthStatus Ok(string service = "subscription-manager-api") =>
        new("ok", service, DateTimeOffset.UtcNow);
}

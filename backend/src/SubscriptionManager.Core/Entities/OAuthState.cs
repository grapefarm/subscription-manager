namespace SubscriptionManager.Core.Entities;

public sealed class OAuthState
{
    public Guid Id { get; set; }
    public string State { get; set; } = string.Empty;
    public Guid UserId { get; set; }
    public string RedirectUri { get; set; } = string.Empty;
    public DateTimeOffset ExpiresAt { get; set; }
    public DateTimeOffset? UsedAt { get; set; }
    public DateTimeOffset CreatedAt { get; set; }
}

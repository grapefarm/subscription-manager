namespace SubscriptionManager.Core.Entities;

public sealed class GmailToken
{
    public Guid Id { get; set; }
    public Guid UserId { get; set; }
    public string EncryptedRefreshToken { get; set; } = string.Empty;
    public DateTimeOffset? AccessTokenExpiresAt { get; set; }
    public DateTimeOffset UpdatedAt { get; set; }
    public string Status { get; set; } = "active";
    public DateTimeOffset? LastScannedAt { get; set; }
    public string? LastErrorCode { get; set; }
}

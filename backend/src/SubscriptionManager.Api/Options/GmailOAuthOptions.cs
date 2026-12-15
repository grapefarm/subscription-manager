namespace SubscriptionManager.Api.Options;

public sealed class GmailOAuthOptions
{
    public const string SectionName = "GmailOAuth";

    public string ClientId { get; set; } = string.Empty;
    public string ClientSecret { get; set; } = string.Empty;
    public string TokenEncryptionKey { get; set; } = string.Empty;
    public string[] AllowedRedirectUris { get; set; } = [];
}

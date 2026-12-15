using System.Text.Json;
using Microsoft.Extensions.Options;
using SubscriptionManager.Api.Options;

namespace SubscriptionManager.Api.Services;

public sealed record GoogleOAuthTokenExchangeResult(
    bool Success,
    string? RefreshToken,
    int? ExpiresInSeconds,
    string? ErrorCode);

public interface IGoogleOAuthClient
{
    Task<GoogleOAuthTokenExchangeResult> ExchangeCodeAsync(
        string code,
        string redirectUri,
        CancellationToken cancellationToken);
}

public sealed class GoogleOAuthClient(
    HttpClient httpClient,
    IOptions<GmailOAuthOptions> options,
    IConfiguration configuration) : IGoogleOAuthClient
{
    private const string TokenEndpoint = "https://oauth2.googleapis.com/token";

    public async Task<GoogleOAuthTokenExchangeResult> ExchangeCodeAsync(
        string code,
        string redirectUri,
        CancellationToken cancellationToken)
    {
        var clientId = !string.IsNullOrWhiteSpace(options.Value.ClientId)
            ? options.Value.ClientId
            : configuration["GOOGLE_OAUTH_CLIENT_ID"] ?? Environment.GetEnvironmentVariable("GOOGLE_OAUTH_CLIENT_ID") ?? string.Empty;
        var clientSecret = !string.IsNullOrWhiteSpace(options.Value.ClientSecret)
            ? options.Value.ClientSecret
            : configuration["GOOGLE_OAUTH_CLIENT_SECRET"] ?? Environment.GetEnvironmentVariable("GOOGLE_OAUTH_CLIENT_SECRET") ?? string.Empty;

        if (string.IsNullOrWhiteSpace(clientId) || string.IsNullOrWhiteSpace(clientSecret))
        {
            return new GoogleOAuthTokenExchangeResult(false, null, null, "oauth_not_configured");
        }

        using var form = new FormUrlEncodedContent(new Dictionary<string, string>
        {
            ["code"] = code,
            ["client_id"] = clientId,
            ["client_secret"] = clientSecret,
            ["redirect_uri"] = redirectUri,
            ["grant_type"] = "authorization_code",
        });

        using var response = await httpClient.PostAsync(TokenEndpoint, form, cancellationToken);
        var payload = await response.Content.ReadAsStringAsync(cancellationToken);

        using var doc = JsonDocument.Parse(payload);
        var root = doc.RootElement;

        if (!response.IsSuccessStatusCode)
        {
            var err = root.TryGetProperty("error", out var errEl) ? errEl.GetString() : "token_exchange_failed";
            return new GoogleOAuthTokenExchangeResult(false, null, null, err);
        }

        var refreshToken = root.TryGetProperty("refresh_token", out var rtEl) ? rtEl.GetString() : null;
        int? expiresIn = root.TryGetProperty("expires_in", out var expEl) && expEl.TryGetInt32(out var expVal)
            ? expVal
            : null;

        return new GoogleOAuthTokenExchangeResult(true, refreshToken, expiresIn, null);
    }
}

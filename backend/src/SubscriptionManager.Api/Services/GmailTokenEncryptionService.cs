using System.Security.Cryptography;
using System.Text;
using Microsoft.Extensions.Options;
using SubscriptionManager.Api.Options;

namespace SubscriptionManager.Api.Services;

public sealed class GmailTokenEncryptionService
{
    private const int NonceSize = 12;
    private const int TagSize = 16;
    private readonly byte[]? _key;

    public GmailTokenEncryptionService(IOptions<GmailOAuthOptions> options, IConfiguration configuration)
    {
        var rawKey = options.Value.TokenEncryptionKey;
        if (string.IsNullOrWhiteSpace(rawKey))
        {
            rawKey = configuration["GMAIL_TOKEN_ENCRYPTION_KEY"]
                ?? Environment.GetEnvironmentVariable("GMAIL_TOKEN_ENCRYPTION_KEY")
                ?? string.Empty;
        }

        if (!string.IsNullOrWhiteSpace(rawKey))
        {
            var decoded = Convert.FromBase64String(rawKey.Trim());
            if (decoded.Length != 32)
            {
                throw new InvalidOperationException("GMAIL_TOKEN_ENCRYPTION_KEY must decode to exactly 32 bytes.");
            }
            _key = decoded;
        }
    }

    public bool IsConfigured => _key is not null;

    public string Encrypt(string plaintext, Guid userId)
    {
        if (_key is null)
        {
            throw new InvalidOperationException("GMAIL_TOKEN_ENCRYPTION_KEY is not configured.");
        }
        if (string.IsNullOrEmpty(plaintext))
        {
            throw new ArgumentException("Plaintext refresh token cannot be empty.", nameof(plaintext));
        }

        var nonce = RandomNumberGenerator.GetBytes(NonceSize);
        var plainBytes = Encoding.UTF8.GetBytes(plaintext);
        var cipherBytes = new byte[plainBytes.Length];
        var tag = new byte[TagSize];
        var aad = Encoding.UTF8.GetBytes(userId.ToString("D"));

        using var aes = new AesGcm(_key, TagSize);
        aes.Encrypt(nonce, plainBytes, cipherBytes, tag, aad);

        var combined = new byte[NonceSize + cipherBytes.Length + TagSize];
        Buffer.BlockCopy(nonce, 0, combined, 0, NonceSize);
        Buffer.BlockCopy(cipherBytes, 0, combined, NonceSize, cipherBytes.Length);
        Buffer.BlockCopy(tag, 0, combined, NonceSize + cipherBytes.Length, TagSize);

        return Convert.ToBase64String(combined);
    }

    public string Decrypt(string encryptedBase64, Guid userId)
    {
        if (_key is null)
        {
            throw new InvalidOperationException("GMAIL_TOKEN_ENCRYPTION_KEY is not configured.");
        }

        var combined = Convert.FromBase64String(encryptedBase64);
        if (combined.Length < NonceSize + TagSize + 1)
        {
            throw new CryptographicException("Encrypted token payload is too short.");
        }

        var nonce = combined.AsSpan(0, NonceSize);
        var cipherLen = combined.Length - NonceSize - TagSize;
        var cipherBytes = combined.AsSpan(NonceSize, cipherLen);
        var tag = combined.AsSpan(NonceSize + cipherLen, TagSize);
        var plainBytes = new byte[cipherLen];
        var aad = Encoding.UTF8.GetBytes(userId.ToString("D"));

        using var aes = new AesGcm(_key, TagSize);
        aes.Decrypt(nonce, cipherBytes, tag, plainBytes, aad);

        return Encoding.UTF8.GetString(plainBytes);
    }
}

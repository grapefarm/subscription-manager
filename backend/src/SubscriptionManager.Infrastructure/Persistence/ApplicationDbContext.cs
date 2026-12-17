using Microsoft.AspNetCore.Identity;
using Microsoft.AspNetCore.Identity.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore;
using SubscriptionManager.Core.Entities;
using SubscriptionManager.Infrastructure.Identity;

namespace SubscriptionManager.Infrastructure.Persistence;

public sealed class ApplicationDbContext(DbContextOptions<ApplicationDbContext> options)
    : IdentityDbContext<ApplicationUser, IdentityRole<Guid>, Guid>(options)
{
    public DbSet<Subscription> Subscriptions => Set<Subscription>();
    public DbSet<RefreshToken> RefreshTokens => Set<RefreshToken>();
    public DbSet<ParsedReceipt> ParsedReceipts => Set<ParsedReceipt>();
    public DbSet<ReminderLog> ReminderLogs => Set<ReminderLog>();
    public DbSet<GmailToken> GmailTokens => Set<GmailToken>();
    public DbSet<OAuthState> OAuthStates => Set<OAuthState>();

    protected override void OnModelCreating(ModelBuilder builder)
    {
        base.OnModelCreating(builder);

        builder.Entity<Subscription>(entity =>
        {
            entity.HasKey(s => s.Id);
            entity.Property(s => s.Name).HasMaxLength(120).IsRequired();
            entity.Property(s => s.Amount).HasPrecision(18, 2);
            entity.Property(s => s.Currency).HasMaxLength(8).IsRequired();
            entity.Property(s => s.Cycle).HasConversion<string>().HasMaxLength(20);
            entity.Property(s => s.Category).HasMaxLength(32).IsRequired();
            entity.Property(s => s.Color).HasMaxLength(32);
            entity.Property(s => s.Status).HasConversion<string>().HasMaxLength(20);
            entity.Property(s => s.Notes).HasMaxLength(200);
            entity.Property(s => s.Source).HasMaxLength(20).IsRequired();
            entity.Property(s => s.GmailMessageId).HasMaxLength(128);
            entity.HasIndex(s => new { s.UserId, s.IsDeleted });
        });

        builder.Entity<RefreshToken>(entity =>
        {
            entity.HasKey(t => t.Id);
            entity.Property(t => t.TokenHash).HasMaxLength(128).IsRequired();
            entity.HasIndex(t => t.TokenHash).IsUnique();
            entity.HasIndex(t => t.UserId);
        });

        builder.Entity<ParsedReceipt>(entity =>
        {
            entity.ToTable("parsed_receipts", t =>
            {
                t.HasCheckConstraint("CK_parsed_receipts_cycle", "cycle IN ('monthly','quarterly','yearly')");
                t.HasCheckConstraint("CK_parsed_receipts_status", "status IN ('pending','confirmed','dismissed')");
            });
            entity.HasKey(r => r.Id);
            entity.Property(r => r.Id).HasColumnName("id");
            entity.Property(r => r.UserId).HasColumnName("user_id");
            entity.Property(r => r.Provider).HasColumnName("provider").HasMaxLength(32).IsRequired();
            entity.Property(r => r.ItemName).HasColumnName("item_name").HasMaxLength(120).IsRequired();
            entity.Property(r => r.Amount).HasColumnName("amount").HasPrecision(18, 2);
            entity.Property(r => r.Currency).HasColumnName("currency").HasMaxLength(8).IsRequired();
            entity.Property(r => r.BillingDate).HasColumnName("billing_date");
            entity.Property(r => r.NextBillingDate).HasColumnName("next_billing_date");
            entity.Property(r => r.GmailMessageId).HasColumnName("gmail_message_id").HasMaxLength(128).IsRequired();
            entity.Property(r => r.RawSnippet).HasColumnName("raw_snippet").HasMaxLength(1000).IsRequired();
            entity.Property(r => r.Cycle)
                .HasColumnName("cycle")
                .HasConversion(
                    v => v.ToString().ToLowerInvariant(),
                    v => ParseCycleSafe(v))
                .HasMaxLength(20)
                .IsRequired();
            entity.Property(r => r.Category).HasColumnName("category").HasMaxLength(32).IsRequired(false);
            entity.Property(r => r.Status)
                .HasColumnName("status")
                .HasConversion(
                    v => v.ToString().ToLowerInvariant(),
                    v => ParseStatusSafe(v))
                .HasMaxLength(20)
                .IsRequired();
            entity.Property(r => r.CreatedAt).HasColumnName("created_at");
            entity.HasIndex(r => new { r.UserId, r.Status });
            entity.HasIndex(r => new { r.UserId, r.GmailMessageId, r.ItemName }).IsUnique();
            entity.HasOne<ApplicationUser>()
                .WithMany()
                .HasForeignKey(r => r.UserId)
                .OnDelete(DeleteBehavior.Cascade);
        });

        builder.Entity<ReminderLog>(entity =>
        {
            entity.HasKey(l => l.Id);
            entity.HasIndex(l => new { l.SubscriptionId, l.BillingDate }).IsUnique();
            entity.HasIndex(l => l.UserId);
        });

        builder.Entity<GmailToken>(entity =>
        {
            entity.ToTable("gmail_tokens", t =>
            {
                t.HasCheckConstraint("CK_gmail_tokens_status", "status IN ('active','revoked')");
            });
            entity.HasKey(t => t.Id);
            entity.Property(t => t.Id).HasColumnName("id");
            entity.Property(t => t.UserId).HasColumnName("user_id");
            entity.Property(t => t.EncryptedRefreshToken).HasColumnName("encrypted_refresh_token").HasMaxLength(2048).IsRequired();
            entity.Property(t => t.AccessTokenExpiresAt).HasColumnName("access_token_expires_at");
            entity.Property(t => t.UpdatedAt).HasColumnName("updated_at");
            entity.Property(t => t.Status).HasColumnName("status").HasMaxLength(20).IsRequired();
            entity.Property(t => t.LastScannedAt).HasColumnName("last_scanned_at");
            entity.Property(t => t.LastErrorCode).HasColumnName("last_error_code").HasMaxLength(64);
            entity.HasIndex(t => t.UserId).IsUnique();
            entity.HasOne<ApplicationUser>()
                .WithMany()
                .HasForeignKey(t => t.UserId)
                .OnDelete(DeleteBehavior.Cascade);
        });

        builder.Entity<OAuthState>(entity =>
        {
            entity.ToTable("oauth_states");
            entity.HasKey(s => s.Id);
            entity.Property(s => s.Id).HasColumnName("id");
            entity.Property(s => s.State).HasColumnName("state").HasMaxLength(128).IsRequired();
            entity.Property(s => s.UserId).HasColumnName("user_id");
            entity.Property(s => s.RedirectUri).HasColumnName("redirect_uri").HasMaxLength(512).IsRequired();
            entity.Property(s => s.ExpiresAt).HasColumnName("expires_at");
            entity.Property(s => s.UsedAt).HasColumnName("used_at");
            entity.Property(s => s.CreatedAt).HasColumnName("created_at");
            entity.HasIndex(s => s.State).IsUnique();
            entity.HasIndex(s => s.UserId);
            entity.HasOne<ApplicationUser>()
                .WithMany()
                .HasForeignKey(s => s.UserId)
                .OnDelete(DeleteBehavior.Cascade);
        });
    }

    private static SubscriptionCycle ParseCycleSafe(string value) =>
        value?.Trim().ToLowerInvariant() switch
        {
            "monthly" => SubscriptionCycle.Monthly,
            "quarterly" => SubscriptionCycle.Quarterly,
            "yearly" => SubscriptionCycle.Yearly,
            _ => SubscriptionCycle.Monthly
        };

    private static ParsedReceiptStatus ParseStatusSafe(string value) =>
        value?.Trim().ToLowerInvariant() switch
        {
            "pending" => ParsedReceiptStatus.Pending,
            "confirmed" => ParsedReceiptStatus.Confirmed,
            "dismissed" => ParsedReceiptStatus.Dismissed,
            _ => ParsedReceiptStatus.Unknown
        };
}

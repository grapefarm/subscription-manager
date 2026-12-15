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

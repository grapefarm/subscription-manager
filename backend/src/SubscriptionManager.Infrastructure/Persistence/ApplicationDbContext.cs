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
            entity.HasKey(r => r.Id);
            entity.Property(r => r.Provider).HasMaxLength(32).IsRequired();
            entity.Property(r => r.ItemName).HasMaxLength(120).IsRequired();
            entity.Property(r => r.Amount).HasPrecision(18, 2);
            entity.Property(r => r.Currency).HasMaxLength(8).IsRequired();
            entity.Property(r => r.GmailMessageId).HasMaxLength(128).IsRequired();
            entity.Property(r => r.RawSnippet).HasMaxLength(500).IsRequired();
            entity.Property(r => r.Status).HasConversion<string>().HasMaxLength(20);
            entity.HasIndex(r => new { r.UserId, r.Status });
            entity.HasIndex(r => new { r.UserId, r.GmailMessageId, r.ItemName }).IsUnique();
        });

        builder.Entity<ReminderLog>(entity =>
        {
            entity.HasKey(l => l.Id);
            entity.HasIndex(l => new { l.SubscriptionId, l.BillingDate }).IsUnique();
            entity.HasIndex(l => l.UserId);
        });
    }
}

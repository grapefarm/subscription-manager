using Microsoft.AspNetCore.Identity;
using Microsoft.EntityFrameworkCore;
using SubscriptionManager.Core.Constants;
using SubscriptionManager.Core.Entities;
using SubscriptionManager.Core.Services;
using SubscriptionManager.Infrastructure.Identity;

namespace SubscriptionManager.Infrastructure.Persistence;

public static class DemoDataSeeder
{
    public static DateOnly GetTaipeiToday() =>
        SubscriptionCalculator.GetTaipeiToday();

    public static async Task SeedAsync(
        ApplicationDbContext db,
        UserManager<ApplicationUser> userManager,
        CancellationToken cancellationToken = default)
    {
        var today = GetTaipeiToday();
        var demoUser = await EnsureDemoUserAsync(userManager);

        var hasSubscriptions = await db.Subscriptions
            .AnyAsync(s => s.UserId == demoUser.Id && !s.IsDeleted, cancellationToken);

        if (hasSubscriptions)
        {
            if (demoUser.LastDemoResetDate is null)
            {
                demoUser.LastDemoResetDate = today;
                await userManager.UpdateAsync(demoUser);
            }
            return;
        }

        await InsertDefaultSubscriptionsAsync(db, demoUser.Id, today, cancellationToken);
        demoUser.LastDemoResetDate = today;
        await userManager.UpdateAsync(demoUser);
    }

    public static async Task EnsureDailyResetIfNeededAsync(
        ApplicationDbContext db,
        UserManager<ApplicationUser> userManager,
        Guid userId,
        CancellationToken cancellationToken = default)
    {
        var user = await userManager.FindByIdAsync(userId.ToString());
        if (user is null || !string.Equals(user.Email, DemoAccountDefaults.Email, StringComparison.OrdinalIgnoreCase))
        {
            return;
        }

        var today = GetTaipeiToday();
        if (user.LastDemoResetDate == today)
        {
            return;
        }

        var existing = await db.Subscriptions
            .Where(s => s.UserId == user.Id)
            .ToListAsync(cancellationToken);

        if (existing.Count > 0)
        {
            db.Subscriptions.RemoveRange(existing);
        }

        var existingReceipts = await db.ParsedReceipts
            .Where(r => r.UserId == user.Id)
            .ToListAsync(cancellationToken);

        if (existingReceipts.Count > 0)
        {
            db.ParsedReceipts.RemoveRange(existingReceipts);
        }

        var existingReminderLogs = await db.ReminderLogs
            .Where(l => l.UserId == user.Id)
            .ToListAsync(cancellationToken);

        if (existingReminderLogs.Count > 0)
        {
            db.ReminderLogs.RemoveRange(existingReminderLogs);
        }

        var existingGmailTokens = await db.GmailTokens
            .Where(t => t.UserId == user.Id)
            .ToListAsync(cancellationToken);

        if (existingGmailTokens.Count > 0)
        {
            db.GmailTokens.RemoveRange(existingGmailTokens);
        }

        if (existing.Count > 0 || existingReceipts.Count > 0 || existingReminderLogs.Count > 0 || existingGmailTokens.Count > 0)
        {
            await db.SaveChangesAsync(cancellationToken);
        }

        await InsertDefaultSubscriptionsAsync(db, user.Id, today, cancellationToken);
        user.LastDemoResetDate = today;
        await userManager.UpdateAsync(user);
    }

    private static async Task<ApplicationUser> EnsureDemoUserAsync(UserManager<ApplicationUser> userManager)
    {
        var demoUser = await userManager.FindByEmailAsync(DemoAccountDefaults.Email);
        if (demoUser is not null)
        {
            return demoUser;
        }

        demoUser = new ApplicationUser
        {
            Id = Guid.NewGuid(),
            UserName = DemoAccountDefaults.Email,
            Email = DemoAccountDefaults.Email,
            EmailConfirmed = true
        };

        var createResult = await userManager.CreateAsync(demoUser, DemoAccountDefaults.Password);
        if (!createResult.Succeeded)
        {
            var errors = string.Join("; ", createResult.Errors.Select(e => e.Description));
            throw new InvalidOperationException($"Failed to seed demo user: {errors}");
        }

        return demoUser;
    }

    private static async Task InsertDefaultSubscriptionsAsync(
        ApplicationDbContext db,
        Guid userId,
        DateOnly today,
        CancellationToken cancellationToken)
    {
        var now = DateTimeOffset.UtcNow;

        var subscriptions = new[]
        {
            new Subscription
            {
                UserId = userId,
                Name = "Netflix",
                Amount = 390.00m,
                Currency = "TWD",
                Cycle = SubscriptionCycle.Monthly,
                BillingDay = 15,
                BillingMonth = null,
                Category = "影音",
                Status = SubscriptionStatus.Active,
                RemindBeforeDays = 3,
                StartDate = today.AddMonths(-6),
                LastUsedDate = today.AddDays(-2),
                CreatedAt = now,
                UpdatedAt = now
            },
            new Subscription
            {
                UserId = userId,
                Name = "Spotify",
                Amount = 149.00m,
                Currency = "TWD",
                Cycle = SubscriptionCycle.Monthly,
                BillingDay = 20,
                BillingMonth = null,
                Category = "音樂",
                Status = SubscriptionStatus.Active,
                RemindBeforeDays = 3,
                StartDate = today.AddMonths(-10),
                LastUsedDate = today.AddDays(-1),
                CreatedAt = now,
                UpdatedAt = now
            },
            new Subscription
            {
                UserId = userId,
                Name = "YouTube",
                Amount = 199.00m,
                Currency = "TWD",
                Cycle = SubscriptionCycle.Monthly,
                BillingDay = 25,
                BillingMonth = null,
                Category = "影音",
                Status = SubscriptionStatus.Active,
                RemindBeforeDays = 3,
                StartDate = today.AddMonths(-8),
                LastUsedDate = today.AddDays(-4),
                CreatedAt = now,
                UpdatedAt = now
            },
            new Subscription
            {
                UserId = userId,
                Name = "iCloud+",
                Amount = 300.00m,
                Currency = "TWD",
                Cycle = SubscriptionCycle.Yearly,
                BillingDay = 10,
                BillingMonth = 6,
                Category = "雲端",
                Status = SubscriptionStatus.Active,
                RemindBeforeDays = 3,
                StartDate = today.AddMonths(-14),
                LastUsedDate = today,
                CreatedAt = now,
                UpdatedAt = now
            },
            new Subscription
            {
                UserId = userId,
                Name = "ChatGPT",
                Amount = 650.00m,
                Currency = "TWD",
                Cycle = SubscriptionCycle.Monthly,
                BillingDay = 5,
                BillingMonth = null,
                Category = "工具",
                Status = SubscriptionStatus.Active,
                RemindBeforeDays = 3,
                StartDate = today.AddMonths(-4),
                LastUsedDate = today.AddDays(-3),
                CreatedAt = now,
                UpdatedAt = now
            }
        };

        db.Subscriptions.AddRange(subscriptions);
        await db.SaveChangesAsync(cancellationToken);
    }
}

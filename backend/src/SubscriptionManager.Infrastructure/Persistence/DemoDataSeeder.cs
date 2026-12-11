using Microsoft.AspNetCore.Identity;
using Microsoft.EntityFrameworkCore;
using SubscriptionManager.Core.Constants;
using SubscriptionManager.Core.Entities;
using SubscriptionManager.Infrastructure.Identity;

namespace SubscriptionManager.Infrastructure.Persistence;

public static class DemoDataSeeder
{
    public static async Task SeedAsync(
        ApplicationDbContext db,
        UserManager<ApplicationUser> userManager,
        CancellationToken cancellationToken = default)
    {
        var demoUser = await userManager.FindByEmailAsync(DemoAccountDefaults.Email);
        if (demoUser is null)
        {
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
        }

        var hasSubscriptions = await db.Subscriptions
            .AnyAsync(s => s.UserId == demoUser.Id && !s.IsDeleted, cancellationToken);

        if (hasSubscriptions)
        {
            return;
        }

        var today = DateOnly.FromDateTime(DateTime.UtcNow);
        var now = DateTimeOffset.UtcNow;

        var subscriptions = new[]
        {
            new Subscription
            {
                UserId = demoUser.Id,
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
                UserId = demoUser.Id,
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
                UserId = demoUser.Id,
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
                UserId = demoUser.Id,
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
                UserId = demoUser.Id,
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

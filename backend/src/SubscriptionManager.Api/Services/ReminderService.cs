using System.Net;
using System.Net.Mail;
using Microsoft.EntityFrameworkCore;
using SubscriptionManager.Api.Contracts;
using SubscriptionManager.Core.Constants;
using SubscriptionManager.Core.Entities;
using SubscriptionManager.Core.Services;
using SubscriptionManager.Infrastructure.Persistence;

namespace SubscriptionManager.Api.Services;

public interface IReminderNotifier
{
    Task NotifyAsync(string email, IReadOnlyList<ReminderItemDto> items, CancellationToken cancellationToken = default);
}

public sealed class LoggingReminderNotifier(
    ILogger<LoggingReminderNotifier> logger,
    IConfiguration configuration) : IReminderNotifier
{
    public async Task NotifyAsync(
        string email,
        IReadOnlyList<ReminderItemDto> items,
        CancellationToken cancellationToken = default)
    {
        if (items.Count == 0)
        {
            return;
        }

        var summary = string.Join(", ", items.Select(i => $"{i.Name} (NT${i.Amount:0.##}, {i.DaysUntilBilling}d)"));
        logger.LogInformation("Billing reminder for {Email}: {Summary}", MaskEmail(email), summary);

        var smtpHost = configuration["Smtp:Host"];
        if (string.IsNullOrWhiteSpace(smtpHost))
        {
            return;
        }

        var smtpPort = configuration.GetValue<int?>("Smtp:Port") ?? 587;
        var smtpUser = configuration["Smtp:Username"];
        var smtpPass = configuration["Smtp:Password"];
        var fromAddress = configuration["Smtp:From"] ?? "noreply@subman.app";

        using var client = new SmtpClient(smtpHost, smtpPort)
        {
            EnableSsl = true,
            Credentials = string.IsNullOrWhiteSpace(smtpUser)
                ? CredentialCache.DefaultNetworkCredentials
                : new NetworkCredential(smtpUser, smtpPass)
        };

        using var message = new MailMessage(fromAddress, email)
        {
            Subject = $"訂閱管家：近期有 {items.Count} 筆訂閱即將扣款",
            Body = $"即將扣款項目：\n" + string.Join("\n", items.Select(i =>
                $"- {i.Name}: {i.Currency} {i.Amount:0.##}（扣款日 {i.NextBillingDate:yyyy-MM-dd}）"))
        };

        await client.SendMailAsync(message, cancellationToken);
    }

    private static string MaskEmail(string email)
    {
        var atIndex = email.IndexOf('@');
        if (atIndex <= 1)
        {
            return "***";
        }
        return $"{email[0]}***{email[atIndex..]}";
    }
}

public sealed class UpcomingBillingReminderService(
    IServiceScopeFactory scopeFactory,
    ILogger<UpcomingBillingReminderService> logger) : BackgroundService
{
    public static TimeSpan CalculateDelayUntilNextTaipeiNineAm(DateTimeOffset utcNow)
    {
        var taipeiOffset = TimeSpan.FromHours(8);
        var taipeiNow = utcNow.ToOffset(taipeiOffset);
        var nextNineAm = new DateTimeOffset(
            taipeiNow.Year,
            taipeiNow.Month,
            taipeiNow.Day,
            9,
            0,
            0,
            taipeiOffset);

        if (taipeiNow >= nextNineAm)
        {
            nextNineAm = nextNineAm.AddDays(1);
        }

        return nextNineAm - taipeiNow;
    }

    public async Task<int> CheckAndNotifyAsync(DateOnly today, CancellationToken cancellationToken = default)
    {
        using var scope = scopeFactory.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
        var notifier = scope.ServiceProvider.GetRequiredService<IReminderNotifier>();

        var activeSubs = await db.Subscriptions
            .Where(s => !s.IsDeleted && s.Status == SubscriptionStatus.Active)
            .ToListAsync(cancellationToken);

        var usersById = await db.Users
            .Where(u => u.Email != null)
            .ToDictionaryAsync(u => u.Id, u => u.Email!, cancellationToken);

        var alreadySentKeys = (await db.ReminderLogs
                .Select(l => new { l.SubscriptionId, l.BillingDate })
                .ToListAsync(cancellationToken))
            .Select(l => (l.SubscriptionId, l.BillingDate))
            .ToHashSet();

        var notificationsSent = 0;

        foreach (var group in activeSubs.GroupBy(s => s.UserId))
        {
            if (!usersById.TryGetValue(group.Key, out var email))
            {
                continue;
            }

            if (string.Equals(email, DemoAccountDefaults.Email, StringComparison.OrdinalIgnoreCase))
            {
                continue;
            }

            var dueSoon = group
                .Select(s =>
                {
                    var nextDate = SubscriptionCalculator.CalculateNextBillingDate(
                        s.Cycle, s.BillingDay, s.BillingMonth, s.StartDate, today);
                    var daysUntil = nextDate.DayNumber - today.DayNumber;
                    return new ReminderItemDto(
                        s.Id,
                        s.Name,
                        s.Amount,
                        s.Currency,
                        nextDate,
                        daysUntil,
                        s.RemindBeforeDays);
                })
                .Where(r => r.DaysUntilBilling >= 0
                    && r.DaysUntilBilling <= r.RemindBeforeDays
                    && !alreadySentKeys.Contains((r.Id, r.NextBillingDate)))
                .OrderBy(r => r.DaysUntilBilling)
                .ToList();

            if (dueSoon.Count == 0)
            {
                continue;
            }

            try
            {
                await notifier.NotifyAsync(email, dueSoon, cancellationToken);

                var now = DateTimeOffset.UtcNow;
                foreach (var item in dueSoon)
                {
                    db.ReminderLogs.Add(new ReminderLog
                    {
                        UserId = group.Key,
                        SubscriptionId = item.Id,
                        BillingDate = item.NextBillingDate,
                        SentAt = now
                    });
                    alreadySentKeys.Add((item.Id, item.NextBillingDate));
                }

                await db.SaveChangesAsync(cancellationToken);
                notificationsSent++;
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                logger.LogError(ex, "Failed to send billing reminder for user {UserId}.", group.Key);
            }
        }

        return notificationsSent;
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        try
        {
            await CheckAndNotifyAsync(SubscriptionCalculator.GetTaipeiToday(), stoppingToken);
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            logger.LogError(ex, "Error during startup billing reminder check.");
        }

        while (!stoppingToken.IsCancellationRequested)
        {
            var delay = CalculateDelayUntilNextTaipeiNineAm(DateTimeOffset.UtcNow);
            await Task.Delay(delay, stoppingToken);

            try
            {
                await CheckAndNotifyAsync(SubscriptionCalculator.GetTaipeiToday(), stoppingToken);
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                logger.LogError(ex, "Error checking scheduled 09:00 Asia/Taipei billing reminders.");
            }
        }
    }
}

using System.Net;
using System.Net.Mail;
using Microsoft.EntityFrameworkCore;
using SubscriptionManager.Api.Contracts;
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

        var notificationsSent = 0;

        foreach (var group in activeSubs.GroupBy(s => s.UserId))
        {
            if (!usersById.TryGetValue(group.Key, out var email))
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
                .Where(r => r.DaysUntilBilling >= 0 && r.DaysUntilBilling <= r.RemindBeforeDays)
                .OrderBy(r => r.DaysUntilBilling)
                .ToList();

            if (dueSoon.Count > 0)
            {
                try
                {
                    await notifier.NotifyAsync(email, dueSoon, cancellationToken);
                    notificationsSent++;
                }
                catch (Exception ex) when (ex is not OperationCanceledException)
                {
                    logger.LogError(ex, "Failed to send billing reminder for user {UserId}.", group.Key);
                }
            }
        }

        return notificationsSent;
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        while (!stoppingToken.IsCancellationRequested)
        {
            try
            {
                await CheckAndNotifyAsync(SubscriptionCalculator.GetTaipeiToday(), stoppingToken);
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                logger.LogError(ex, "Error checking upcoming billing reminders.");
            }

            await Task.Delay(TimeSpan.FromHours(24), stoppingToken);
        }
    }
}

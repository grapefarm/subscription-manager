using Microsoft.AspNetCore.Identity;

namespace SubscriptionManager.Infrastructure.Identity;

public sealed class ApplicationUser : IdentityUser<Guid>
{
    public DateTimeOffset CreatedAt { get; set; } = DateTimeOffset.UtcNow;
    public DateOnly? LastDemoResetDate { get; set; }
}

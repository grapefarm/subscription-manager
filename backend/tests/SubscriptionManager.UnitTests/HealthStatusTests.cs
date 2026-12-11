using SubscriptionManager.Core;

namespace SubscriptionManager.UnitTests;

public class HealthStatusTests
{
    [Fact]
    public void Ok_ReturnsExpectedDefaultServiceAndStatus()
    {
        var result = HealthStatus.Ok();

        Assert.Equal("ok", result.Status);
        Assert.Equal("subscription-manager-api", result.Service);
        Assert.True(result.Timestamp <= DateTimeOffset.UtcNow);
    }
}

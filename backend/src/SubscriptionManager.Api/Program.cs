using System.Security.Claims;
using System.Text;
using System.Text.Json.Serialization;
using Microsoft.AspNetCore.Authentication.JwtBearer;
using Microsoft.AspNetCore.Identity;
using Microsoft.EntityFrameworkCore;
using Microsoft.IdentityModel.Tokens;
using SubscriptionManager.Api.Contracts;
using SubscriptionManager.Api.Options;
using SubscriptionManager.Api.Services;
using SubscriptionManager.Core;
using SubscriptionManager.Core.Constants;
using SubscriptionManager.Infrastructure.Identity;
using SubscriptionManager.Infrastructure.Persistence;

var builder = WebApplication.CreateBuilder(args);

builder.Services.ConfigureHttpJsonOptions(options =>
{
    options.SerializerOptions.Converters.Add(new JsonStringEnumConverter());
});

builder.Services.AddOpenApi();
builder.Services.AddCors(options =>
{
    options.AddPolicy("Frontend", policy =>
    {
        var origins = builder.Configuration.GetSection("Cors:AllowedOrigins").Get<string[]>()
            ?? ["http://localhost:5173"];

        policy.WithOrigins(origins)
            .AllowAnyHeader()
            .AllowAnyMethod();
    });
});

var jwtOptions = builder.Configuration.GetSection(JwtOptions.SectionName).Get<JwtOptions>() ?? new JwtOptions();
if (string.IsNullOrWhiteSpace(jwtOptions.Secret) || Encoding.UTF8.GetByteCount(jwtOptions.Secret) < 32)
{
    throw new InvalidOperationException("Jwt:Secret must be configured and at least 32 bytes long.");
}

builder.Services.Configure<JwtOptions>(options =>
{
    options.Secret = jwtOptions.Secret;
    options.Issuer = jwtOptions.Issuer;
    options.Audience = jwtOptions.Audience;
    options.AccessTokenMinutes = jwtOptions.AccessTokenMinutes;
    options.RefreshTokenDays = jwtOptions.RefreshTokenDays;
});

var connectionString = builder.Configuration.GetConnectionString("DefaultConnection");
if (string.IsNullOrWhiteSpace(connectionString))
{
    throw new InvalidOperationException("ConnectionStrings:DefaultConnection must be configured.");
}

builder.Services.AddDbContext<ApplicationDbContext>(options =>
{
    options.UseNpgsql(connectionString);
});

builder.Services
    .AddIdentityCore<ApplicationUser>(options =>
    {
        options.User.RequireUniqueEmail = true;
        options.Password.RequiredLength = 8;
        options.Password.RequireDigit = true;
        options.Password.RequireUppercase = true;
        options.Password.RequireLowercase = true;
        options.Password.RequireNonAlphanumeric = false;
    })
    .AddEntityFrameworkStores<ApplicationDbContext>()
    .AddSignInManager()
    .AddDefaultTokenProviders();

builder.Services
    .AddAuthentication(JwtBearerDefaults.AuthenticationScheme)
    .AddJwtBearer(options =>
    {
        options.TokenValidationParameters = new TokenValidationParameters
        {
            ValidateIssuer = true,
            ValidateAudience = true,
            ValidateLifetime = true,
            ValidateIssuerSigningKey = true,
            ValidIssuer = jwtOptions.Issuer,
            ValidAudience = jwtOptions.Audience,
            IssuerSigningKey = new SymmetricSecurityKey(Encoding.UTF8.GetBytes(jwtOptions.Secret)),
            ClockSkew = TimeSpan.FromSeconds(30)
        };
    });

builder.Services.AddAuthorization();
builder.Services.AddScoped<TokenService>();

var app = builder.Build();

using (var scope = app.Services.CreateScope())
{
    var db = scope.ServiceProvider.GetRequiredService<ApplicationDbContext>();
    var userManager = scope.ServiceProvider.GetRequiredService<UserManager<ApplicationUser>>();
    if (db.Database.IsRelational())
    {
        await db.Database.MigrateAsync();
    }
    else
    {
        await db.Database.EnsureCreatedAsync();
    }
    await DemoDataSeeder.SeedAsync(db, userManager);
}

if (app.Environment.IsDevelopment())
{
    app.MapOpenApi();
}

app.UseCors("Frontend");
app.UseAuthentication();
app.UseAuthorization();

app.MapGet("/health", () => Results.Ok(HealthStatus.Ok()))
    .WithName("HealthCheck");

var authGroup = app.MapGroup("/api/auth");

authGroup.MapPost("/register", async (
    RegisterRequest request,
    UserManager<ApplicationUser> userManager,
    TokenService tokenService,
    CancellationToken ct) =>
{
    if (string.IsNullOrWhiteSpace(request.Email) || string.IsNullOrWhiteSpace(request.Password))
    {
        return Results.BadRequest(new { message = "請輸入電子郵件與密碼。" });
    }

    var email = request.Email.Trim().ToLowerInvariant();

    var existing = await userManager.FindByEmailAsync(email);
    if (existing is not null)
    {
        return Results.Conflict(new { message = "此電子郵件已註冊。" });
    }

    var user = new ApplicationUser
    {
        Id = Guid.NewGuid(),
        UserName = email,
        Email = email,
        EmailConfirmed = true
    };

    var result = await userManager.CreateAsync(user, request.Password);
    if (!result.Succeeded)
    {
        return Results.BadRequest(new
        {
            message = "註冊失敗，請確認密碼格式。",
            errors = result.Errors.Select(e => e.Description)
        });
    }

    var pair = await tokenService.IssueTokensAsync(user, ct);
    return Results.Created("/api/auth/me", new AuthResponse(
        pair.AccessToken,
        pair.RefreshToken,
        pair.ExpiresAt,
        new AuthUserDto(user.Id, user.Email!)));
});

authGroup.MapPost("/login", async (
    LoginRequest request,
    UserManager<ApplicationUser> userManager,
    TokenService tokenService,
    CancellationToken ct) =>
{
    if (string.IsNullOrWhiteSpace(request.Email) || string.IsNullOrWhiteSpace(request.Password))
    {
        return Results.BadRequest(new { message = "請輸入電子郵件與密碼。" });
    }

    var email = request.Email.Trim().ToLowerInvariant();
    var user = await userManager.FindByEmailAsync(email);
    if (user is null || !await userManager.CheckPasswordAsync(user, request.Password))
    {
        return Results.Unauthorized();
    }

    var pair = await tokenService.IssueTokensAsync(user, ct);
    return Results.Ok(new AuthResponse(
        pair.AccessToken,
        pair.RefreshToken,
        pair.ExpiresAt,
        new AuthUserDto(user.Id, user.Email!)));
});

authGroup.MapPost("/demo", async (
    UserManager<ApplicationUser> userManager,
    ApplicationDbContext db,
    TokenService tokenService,
    CancellationToken ct) =>
{
    await DemoDataSeeder.SeedAsync(db, userManager, ct);
    var demoUser = await userManager.FindByEmailAsync(DemoAccountDefaults.Email);
    if (demoUser is null)
    {
        return Results.Problem("Demo user could not be initialized.");
    }

    var pair = await tokenService.IssueTokensAsync(demoUser, ct);
    return Results.Ok(new AuthResponse(
        pair.AccessToken,
        pair.RefreshToken,
        pair.ExpiresAt,
        new AuthUserDto(demoUser.Id, demoUser.Email!)));
});

authGroup.MapPost("/refresh", async (
    RefreshRequest request,
    UserManager<ApplicationUser> userManager,
    TokenService tokenService,
    CancellationToken ct) =>
{
    if (string.IsNullOrWhiteSpace(request.RefreshToken))
    {
        return Results.Unauthorized();
    }

    var existingToken = await tokenService.ValidateAndRevokeRefreshTokenAsync(request.RefreshToken, ct);
    if (existingToken is null)
    {
        return Results.Unauthorized();
    }

    var user = await userManager.FindByIdAsync(existingToken.UserId.ToString());
    if (user is null)
    {
        return Results.Unauthorized();
    }

    var pair = await tokenService.IssueTokensAsync(user, ct);
    return Results.Ok(new AuthResponse(
        pair.AccessToken,
        pair.RefreshToken,
        pair.ExpiresAt,
        new AuthUserDto(user.Id, user.Email!)));
});

authGroup.MapGet("/me", (ClaimsPrincipal principal) =>
{
    var idClaim = principal.FindFirstValue(ClaimTypes.NameIdentifier);
    var emailClaim = principal.FindFirstValue(ClaimTypes.Email)
        ?? principal.FindFirstValue("email");

    if (!Guid.TryParse(idClaim, out var userId) || string.IsNullOrWhiteSpace(emailClaim))
    {
        return Results.Unauthorized();
    }

    return Results.Ok(new AuthUserDto(userId, emailClaim));
}).RequireAuthorization();

app.MapGet("/api/subscriptions", async (
    ClaimsPrincipal principal,
    ApplicationDbContext db,
    CancellationToken ct) =>
{
    var idClaim = principal.FindFirstValue(ClaimTypes.NameIdentifier);
    if (!Guid.TryParse(idClaim, out var userId))
    {
        return Results.Unauthorized();
    }

    var items = await db.Subscriptions
        .Where(s => s.UserId == userId && !s.IsDeleted)
        .OrderBy(s => s.BillingDay)
        .Select(s => new SubscriptionDto(
            s.Id,
            s.Name,
            s.Amount,
            s.Currency,
            s.Cycle.ToString().ToLowerInvariant(),
            s.BillingDay,
            s.BillingMonth,
            s.Category,
            s.Status.ToString().ToLowerInvariant(),
            s.RemindBeforeDays,
            s.StartDate,
            s.LastUsedDate))
        .ToListAsync(ct);

    return Results.Ok(items);
}).RequireAuthorization();

app.Run();

public partial class Program;

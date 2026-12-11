FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
WORKDIR /src

COPY SubscriptionManager.sln ./
COPY src/SubscriptionManager.Core/SubscriptionManager.Core.csproj src/SubscriptionManager.Core/
COPY src/SubscriptionManager.Infrastructure/SubscriptionManager.Infrastructure.csproj src/SubscriptionManager.Infrastructure/
COPY src/SubscriptionManager.Api/SubscriptionManager.Api.csproj src/SubscriptionManager.Api/
COPY tests/SubscriptionManager.UnitTests/SubscriptionManager.UnitTests.csproj tests/SubscriptionManager.UnitTests/

RUN dotnet restore SubscriptionManager.sln

COPY . .
RUN dotnet publish src/SubscriptionManager.Api/SubscriptionManager.Api.csproj -c Release -o /app/publish --no-restore

FROM mcr.microsoft.com/dotnet/aspnet:10.0 AS runtime
WORKDIR /app
EXPOSE 8080
ENV ASPNETCORE_URLS=http://+:8080

COPY --from=build /app/publish .
ENTRYPOINT ["dotnet", "SubscriptionManager.Api.dll"]

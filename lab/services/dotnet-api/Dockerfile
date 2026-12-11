FROM mcr.microsoft.com/dotnet/sdk:8.0 AS build
WORKDIR /src
COPY dotnet-api.csproj ./
RUN dotnet restore dotnet-api.csproj
COPY Program.cs ./
RUN dotnet publish dotnet-api.csproj -c Release -o /out --no-restore

FROM mcr.microsoft.com/dotnet/aspnet:8.0
WORKDIR /app
COPY --from=build /out ./
ENV ASPNETCORE_URLS=http://+:8003
EXPOSE 8003
ENTRYPOINT ["dotnet", "dotnet-api.dll"]

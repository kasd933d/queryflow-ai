<#
.SYNOPSIS
  Sync the database values in deploy-secrets/render-env.txt with
  deploy-secrets/admin.env, including the TiDB Cloud Starter user prefix.

.DESCRIPTION
  TiDB Cloud Starter (and Essential) is multi-tenant: every database user name
  must carry the instance prefix, so the admin account looks like
  "<prefix>.root" and the app accounts must be "<prefix>.qf_reader",
  "<prefix>.qf_writer" and "<prefix>.qf_audit". The prefix is taken from
  DB_ADMIN_USER in admin.env (everything before the first dot), so the three
  accounts the setup script creates and the three user names you paste into
  Render are always identical.

  What this updates in render-env.txt (and only this):
    DB_HOST, DB_PORT      copied from admin.env when they are filled in there
    DB_READ_USER, DB_WRITE_USER, DB_AUDIT_USER, DB_AUTH_USER
                          base name kept, prefix added (or removed when
                          admin.env has no prefix, e.g. a plain local MySQL)

  Every other line - passwords, APP_SECRET_KEY, CORS_ORIGINS, GEMINI_API_KEY -
  is left untouched, and no value is ever printed. Safe to re-run.

  scripts/cloud_setup.ps1 calls this automatically before it creates anything,
  so running it by hand is only useful to prepare the file early.

.EXAMPLE
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/make_env.ps1

.EXAMPLE
  # Preview without writing: shows the names that would be used.
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/make_env.ps1 -WhatIfOnly
#>
param(
    [string]$AdminEnv  = "deploy-secrets/admin.env",
    [string]$RenderEnv = "deploy-secrets/render-env.txt",
    # Overrides the prefix detected from DB_ADMIN_USER (rarely needed).
    [string]$DbPrefix  = "",
    [switch]$WhatIfOnly,
    [switch]$Quiet
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not $RepoRoot) { $RepoRoot = (Get-Location).Path }

function Resolve-RepoPath([string]$Path) {
    if ([System.IO.Path]::IsPathRooted($Path)) { return $Path }
    return (Join-Path $RepoRoot $Path)
}

function Read-EnvFile([string]$Path) {
    $map = @{}
    foreach ($line in Get-Content -LiteralPath $Path -Encoding UTF8) {
        $trim = $line.Trim()
        if (-not $trim -or $trim.StartsWith("#")) { continue }
        $eq = $trim.IndexOf("=")
        if ($eq -lt 1) { continue }
        $map[$trim.Substring(0, $eq).Trim()] = $trim.Substring($eq + 1).Trim()
    }
    return $map
}

function Fail([string]$Message) {
    Write-Host ""
    Write-Host "FAILED: $Message" -ForegroundColor Red
    exit 1
}

$adminPath = Resolve-RepoPath $AdminEnv
$renderPath = Resolve-RepoPath $RenderEnv

foreach ($pair in @(@("admin env", $adminPath), @("render env", $renderPath))) {
    if (-not (Test-Path -LiteralPath $pair[1])) {
        Fail ("missing {0} file: {1}" -f $pair[0], $pair[1])
    }
}

$admin = Read-EnvFile $adminPath
$render = Read-EnvFile $renderPath

$dbHost = [string]$admin["DB_HOST"]
$dbPort = [string]$admin["DB_PORT"]
$adminUser = [string]$admin["DB_ADMIN_USER"]

# "<prefix>.root" -> "<prefix>". No dot means a plain MySQL/MariaDB account.
if (-not $DbPrefix -and $adminUser -and $adminUser.Contains(".")) {
    $DbPrefix = $adminUser.Substring(0, $adminUser.IndexOf("."))
}
$DbPrefix = $DbPrefix.Trim()

$targets = [ordered]@{}
if ($dbHost) { $targets["DB_HOST"] = $dbHost }
if ($dbPort) { $targets["DB_PORT"] = $dbPort }

foreach ($pair in @(
        @("DB_READ_USER",  "qf_reader"),
        @("DB_WRITE_USER", "qf_writer"),
        @("DB_AUDIT_USER", "qf_audit"),
        @("DB_AUTH_USER",  "qf_auth"))) {
    $current = [string]$render[$pair[0]]
    if (-not $current) { $current = $pair[1] }
    # Drop an old prefix so re-running never stacks "abc.abc.qf_reader".
    $base = $current
    if ($base.Contains(".")) { $base = $base.Substring($base.IndexOf(".") + 1) }
    if (-not $base) { $base = $pair[1] }
    if ($DbPrefix) {
        $targets[$pair[0]] = "$DbPrefix.$base"
    } else {
        $targets[$pair[0]] = $base
    }
}

if (-not $Quiet) {
    Write-Host "QueryFlow AI cloud env sync"
    Write-Host ("  admin env:  {0}" -f $adminPath)
    Write-Host ("  render env: {0}" -f $renderPath)
    Write-Host ("  host/port:  {0}:{1}" -f $(if ($dbHost) { $dbHost } else { "(unchanged)" }), $(if ($dbPort) { $dbPort } else { "(unchanged)" }))
    Write-Host ("  prefix:     {0}" -f $(if ($DbPrefix) { $DbPrefix } else { "(none)" }))
    foreach ($key in @("DB_READ_USER", "DB_WRITE_USER", "DB_AUDIT_USER", "DB_AUTH_USER")) {
        Write-Host ("  {0,-13} {1}" -f ($key + ":"), $targets[$key])
    }
}

if ($WhatIfOnly) {
    Write-Host "  (dry run: render-env.txt not modified)"
    exit 0
}

$lines = @(Get-Content -LiteralPath $renderPath -Encoding UTF8)
$written = @{}
$out = New-Object System.Collections.Generic.List[string]
$pattern = [regex]'^(\s*)([A-Za-z_][A-Za-z0-9_]*)\s*=[ \t]*(.*)$'
foreach ($line in $lines) {
    $match = $pattern.Match($line)
    if ($match.Success -and $targets.Contains($match.Groups[2].Value)) {
        $key = $match.Groups[2].Value
        $out.Add(("{0}{1}={2}" -f $match.Groups[1].Value, $key, $targets[$key]))
        $written[$key] = $true
    } else {
        $out.Add($line)
    }
}
# A trimmed-down render-env.txt may be missing a key entirely.
foreach ($key in $targets.Keys) {
    if (-not $written.ContainsKey($key)) { $out.Add(("{0}={1}" -f $key, $targets[$key])) }
}

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllLines($renderPath, $out, $utf8NoBom)

if (-not $Quiet) {
    Write-Host "  render-env.txt updated. Passwords and keys were not touched." -ForegroundColor Green
}
exit 0

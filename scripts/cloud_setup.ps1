<#
.SYNOPSIS
  One-shot, idempotent cloud setup for QueryFlow AI: import the schema and the
  least-privilege accounts into a hosted MySQL, create the first admin, verify.

.DESCRIPTION
  Reads (all untracked, generated locally):
    deploy-secrets/admin.env              host, port, admin account, CA path
    deploy-secrets/render-env.txt         DB_* accounts/names/passwords
    deploy-secrets/grants_cloud.rendered.sql
    db/schema.sql
    backend/.venv/Scripts/python.exe

  Safe to re-run: an existing schema is left alone, the three account passwords
  are re-aligned with render-env.txt, and create_user.py updates the admin
  instead of creating a duplicate. It never prints a password: the mysql client
  gets them through MYSQL_PWD, and password-bearing SQL is written to a
  temporary file with no spaces in its path that is deleted afterwards.

  TiDB Cloud Starter: every database user name carries the instance prefix, so
  an admin account looks like "<prefix>.root" and the app accounts have to be
  "<prefix>.qf_reader", "<prefix>.qf_writer" and "<prefix>.qf_audit". This
  script reads admin.env first, runs scripts/make_env.ps1 (which copies the
  host/port and adds the prefix to the three DB_*_USER values in
  render-env.txt), then creates the accounts under exactly those names, so the
  SQL and the Render environment cannot drift apart. With a plain MySQL admin
  (no dot in the user name) nothing is prefixed.

  For automated dry runs only: set QF_ADMIN_USERNAME and QF_ADMIN_PASSWORD to
  skip the interactive prompts. Never set those two for a real run.

.EXAMPLE
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/cloud_setup.ps1

.EXAMPLE
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/cloud_setup.ps1 `
    -AdminEnv .\tmp\admin.env -RenderEnv .\tmp\render-env.txt `
    -GrantsSql .\tmp\grants.sql -SchemaSql .\tmp\schema.sql -DatabaseName queryflow_cloudtest
#>
param(
    [string]$AdminEnv   = "deploy-secrets/admin.env",
    [string]$RenderEnv  = "deploy-secrets/render-env.txt",
    [string]$GrantsSql  = "deploy-secrets/grants_cloud.rendered.sql",
    [string]$SchemaSql  = "db/schema.sql",
    [string]$DatabaseName = "",
    [string]$FirstAdminEnv = "",
    [string]$MysqlExe   = "",
    [string]$PythonExe  = "backend/.venv/Scripts/python.exe"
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

function Get-Value($Map, [string]$Key) {
    if ($Map.ContainsKey($Key)) { return [string]$Map[$Key] }
    return ""
}

# ---------------------------------------------------------------- inputs
$adminEnvPath = Resolve-RepoPath $AdminEnv
if (-not $FirstAdminEnv) {
    $FirstAdminEnv = Join-Path (Split-Path -Parent $adminEnvPath) "first-admin.env"
}
$renderEnvPath = Resolve-RepoPath $RenderEnv
$grantsPath = Resolve-RepoPath $GrantsSql
$schemaPath = Resolve-RepoPath $SchemaSql
$pythonPath = Resolve-RepoPath $PythonExe

foreach ($pair in @(@("admin env", $adminEnvPath), @("render env", $renderEnvPath),
                    @("rendered grants", $grantsPath), @("schema", $schemaPath),
                    @("python", $pythonPath))) {
    if (-not (Test-Path -LiteralPath $pair[1])) {
        Fail ("missing {0} file: {1}" -f $pair[0], $pair[1])
    }
}

if (-not $MysqlExe) {
    foreach ($candidate in @("C:\xampp\mysql\bin\mysql.exe", "C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe")) {
        if (Test-Path -LiteralPath $candidate) { $MysqlExe = $candidate; break }
    }
    if (-not $MysqlExe) {
        $found = Get-Command mysql.exe -ErrorAction SilentlyContinue
        if ($found) { $MysqlExe = $found.Source }
    }
}
if (-not $MysqlExe -or -not (Test-Path -LiteralPath $MysqlExe)) {
    Fail "mysql client not found. Pass -MysqlExe 'C:\xampp\mysql\bin\mysql.exe'."
}

$admin = Read-EnvFile $adminEnvPath

# TiDB Cloud Starter user names carry the instance prefix. make_env.ps1 copies
# the host/port from admin.env and prefixes the three app accounts in
# render-env.txt; running it here keeps the accounts created below and the
# values pasted into Render in lockstep.
$envSync = Join-Path $PSScriptRoot "make_env.ps1"
if (Test-Path -LiteralPath $envSync) {
    & $envSync -AdminEnv $adminEnvPath -RenderEnv $renderEnvPath -Quiet
    if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) { Fail "scripts/make_env.ps1 failed (see its message above)" }
} else {
    Write-Host "warning: scripts/make_env.ps1 not found; render-env.txt is used as-is." -ForegroundColor Yellow
}

$render = Read-EnvFile $renderEnvPath

$dbHost     = Get-Value $admin  "DB_HOST"
$dbPort     = Get-Value $admin  "DB_PORT"
$adminUser  = Get-Value $admin  "DB_ADMIN_USER"
$adminPass  = Get-Value $admin  "DB_ADMIN_PASSWORD"
$caCertRel  = Get-Value $admin  "CA_CERT_FILE"

$readerUser = Get-Value $render "DB_READ_USER"
$readerPass = Get-Value $render "DB_READ_PASSWORD"
$writerUser = Get-Value $render "DB_WRITE_USER"
$writerPass = Get-Value $render "DB_WRITE_PASSWORD"
$auditUser  = Get-Value $render "DB_AUDIT_USER"
$auditPass  = Get-Value $render "DB_AUDIT_PASSWORD"
# Public sign-up only: SELECT + INSERT on app_users (see db/grants_cloud.sql).
$authUser   = Get-Value $render "DB_AUTH_USER"
$authPass   = Get-Value $render "DB_AUTH_PASSWORD"
if (-not $DatabaseName) {
    $DatabaseName = Get-Value $render "DB_NAME"
    if (-not $DatabaseName) { $DatabaseName = "queryflow" }
}

$missing = @()
if (-not $dbHost)     { $missing += "admin.env: DB_HOST" }
if (-not $dbPort)     { $missing += "admin.env: DB_PORT" }
if (-not $adminUser)  { $missing += "admin.env: DB_ADMIN_USER" }
if (-not $adminPass)  { $missing += "admin.env: DB_ADMIN_PASSWORD" }
foreach ($item in @(
        @("render-env.txt: DB_READ_USER", $readerUser),
        @("render-env.txt: DB_READ_PASSWORD", $readerPass),
        @("render-env.txt: DB_WRITE_USER", $writerUser),
        @("render-env.txt: DB_WRITE_PASSWORD", $writerPass),
        @("render-env.txt: DB_AUDIT_USER", $auditUser),
        @("render-env.txt: DB_AUDIT_PASSWORD", $auditPass),
        @("render-env.txt: DB_AUTH_USER", $authUser),
        @("render-env.txt: DB_AUTH_PASSWORD", $authPass))) {
    if (-not $item[1]) { $missing += $item[0] }
}
if ($missing.Count -gt 0) {
    Fail ("these values are still empty:`n  " + ($missing -join "`n  "))
}

$isLocal = @("localhost", "127.0.0.1", "::1") -contains $dbHost

$caCertPath = ""
if (-not $isLocal) {
    if (-not $caCertRel) { Fail "admin.env: CA_CERT_FILE is empty" }
    $caCertPath = Resolve-RepoPath $caCertRel
    if (-not (Test-Path -LiteralPath $caCertPath)) {
        Fail ("missing CA certificate: {0}`nDownload it from TiDB Cloud -> your instance -> Connect -> CA cert (on other providers: Aiven Overview -> CA Certificate)." -f $caCertPath)
    }
}

# One mysql client, two different TLS flag spellings.
$tlsArgs = @()
if (-not $isLocal) {
    $tlsArgs = @("--ssl-ca=$caCertPath")
    $clientVersion = ((& $MysqlExe --version 2>&1) | Out-String)
    if ($clientVersion -match "MariaDB") {
        $tlsArgs += "--ssl-verify-server-cert"
    } else {
        # TiDB Cloud Starter documents --ssl-mode=VERIFY_IDENTITY: the CA is
        # checked and the certificate host name must match DB_HOST.
        $tlsArgs += "--ssl-mode=VERIFY_IDENTITY"
    }
}

# A path without spaces for the SQL files mysql has to read (source in -e is
# fragile with spaces, so the schema and the rendered grants are copied there).
$tempRoot = $env:Public
if (-not $tempRoot) { $tempRoot = $env:TEMP }
# Forward slashes so the mysql client's `source` command reads the path as-is.
$tmpDir = (Join-Path $tempRoot ("qf-cloud-setup-" + [guid]::NewGuid().ToString("N"))).Replace('\', '/')
New-Item -ItemType Directory -Path $tmpDir -Force | Out-Null

function Remove-TempFiles {
    try { Remove-Item -LiteralPath $tmpDir -Recurse -Force -ErrorAction SilentlyContinue } catch { }
}

function Invoke-MySql {
    param(
        [Parameter(Mandatory)][string]$User,
        [Parameter(Mandatory)][string]$Password,
        [string]$Database = "",
        [string]$Statement = "",
        [string]$SqlFile = ""
    )
    $arguments = @(
        "--host=$dbHost", "--port=$dbPort", "--user=$User", "--connect-timeout=20",
        "--default-character-set=utf8mb4", "--batch", "--skip-column-names"
    ) + $tlsArgs
    if ($Database) { $arguments += "--database=$Database" }
    if ($Statement) {
        $arguments += "-e"
        $arguments += $Statement
    } elseif ($SqlFile) {
        # The mysql client only accepts a path without backslashes or spaces here.
        $arguments += "-e"
        $arguments += ("source " + (($SqlFile -replace '\\', '/')))
    }

    $previousEap = $ErrorActionPreference
    $previousPwd = $env:MYSQL_PWD
    $ErrorActionPreference = "Continue"
    $env:MYSQL_PWD = $Password
    try {
        $output = & $MysqlExe @arguments 2>&1
        $code = $LASTEXITCODE
    } finally {
        if ($null -eq $previousPwd) {
            Remove-Item Env:MYSQL_PWD -ErrorAction SilentlyContinue
        } else {
            $env:MYSQL_PWD = $previousPwd
        }
        $ErrorActionPreference = $previousEap
    }

    $text = (($output | Where-Object { $_ -ne $null }) | Out-String).Trim()
    return [pscustomobject]@{ ExitCode = [int]$code; Output = $text }
}

Write-Host "QueryFlow AI cloud setup"
Write-Host ("  mysql: {0}" -f $MysqlExe)
Write-Host ("  target: {0}:{1} / database {2} (tls: {3})" -f $dbHost, $dbPort, $DatabaseName, (-not $isLocal))
Write-Host ""

try {
    # ------------------------------------------------ 1. connectivity
    Write-Host "[1/6] Testing connectivity as the admin account ..."
    $ping = Invoke-MySql -User $adminUser -Password $adminPass -Statement "SELECT VERSION()"
    if ($ping.ExitCode -ne 0) {
        Write-Host $ping.Output
        Fail @"
could not connect to $dbHost`:$dbPort as $adminUser.
Check admin.env (host, port, admin user, admin password), the provider's IP
allowlist (TiDB Cloud Starter: Data Access -> IP Access List; Render's outbound
addresses must be allowed), and the CA certificate at $caCertPath.
"@
    }
    Write-Host ("      connected to MySQL {0}" -f ($ping.Output -split "`r?`n")[0])

    # ------------------------------------------------ 2. database
    Write-Host "[2/6] Ensuring the database exists ..."
    $createDb = 'CREATE DATABASE IF NOT EXISTS `' + $DatabaseName + '` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;'
    $created = Invoke-MySql -User $adminUser -Password $adminPass -Statement $createDb
    if ($created.ExitCode -ne 0) { Write-Host $created.Output; Fail "could not create database $DatabaseName" }
    Write-Host "      database present (or already existed)."

    # ------------------------------------------------ 3. schema
    Write-Host "[3/6] Importing the schema when it is missing ..."
    $countQuery = "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = '$DatabaseName';"
    $tableCount = Invoke-MySql -User $adminUser -Password $adminPass -Statement $countQuery
    if ($tableCount.ExitCode -ne 0) { Write-Host $tableCount.Output; Fail "could not count the tables in $DatabaseName" }
    $existing = 0
    [void][int]::TryParse(($tableCount.Output -split "`r?`n")[0], [ref]$existing)

    if ($existing -gt 0) {
        Write-Host ("      {0} tables already present; leaving the schema untouched (safe re-run)." -f $existing)
    } else {
        $schemaCopy = "$tmpDir/schema.sql"
        $schemaText = Get-Content -LiteralPath $schemaPath -Raw -Encoding UTF8
        # The schema is written for the default database name; follow
        # -DatabaseName (or DB_NAME) when it is different.
        if ($DatabaseName -ne "queryflow") {
            $schemaText = $schemaText -creplace "queryflow", $DatabaseName
        }
        [System.IO.File]::WriteAllText($schemaCopy, $schemaText, (New-Object System.Text.UTF8Encoding($false)))
        $imported = Invoke-MySql -User $adminUser -Password $adminPass -SqlFile $schemaCopy
        if ($imported.ExitCode -ne 0) { Write-Host $imported.Output; Fail "db/schema.sql failed to import" }
        Write-Host "      schema imported."
    }

    # ------------------------------------------------ 4. accounts
    Write-Host "[4/6] Creating the least-privilege accounts ..."
    $grantsCopy = "$tmpDir/grants.sql"
    # db/grants_cloud.sql is written with the default account names and the
    # default database name. Rewrite both to whatever this deployment uses:
    # TiDB Cloud Starter needs "<prefix>.qf_reader" and friends.
    $grantsText = Get-Content -LiteralPath $grantsPath -Raw -Encoding UTF8
    $grantsText = $grantsText.Replace("'qf_reader'", "'$readerUser'")
    $grantsText = $grantsText.Replace("'qf_writer'", "'$writerUser'")
    $grantsText = $grantsText.Replace("'qf_audit'", "'$auditUser'")
    $grantsText = $grantsText.Replace("'qf_auth'", "'$authUser'")
    if ($DatabaseName -ne "queryflow") {
        $grantsText = $grantsText -creplace "queryflow\.", "$DatabaseName."
    }
    [System.IO.File]::WriteAllText($grantsCopy, $grantsText, (New-Object System.Text.UTF8Encoding($false)))
    $grantsResult = Invoke-MySql -User $adminUser -Password $adminPass -SqlFile $grantsCopy
    if ($grantsResult.ExitCode -ne 0) { Write-Host $grantsResult.Output; Fail "the rendered grants failed to import" }

    # Re-running never re-prompts: align the account passwords with the ones in
    # render-env.txt, so the Render environment and MySQL cannot drift apart.
    $alterFile = "$tmpDir/alter.sql"
    $alterLines = @(
        "ALTER USER '{0}'@'%' IDENTIFIED BY '{1}';" -f $readerUser, $readerPass,
        "ALTER USER '{0}'@'%' IDENTIFIED BY '{1}';" -f $writerUser, $writerPass,
        "ALTER USER '{0}'@'%' IDENTIFIED BY '{1}';" -f $auditUser,  $auditPass,
        "ALTER USER '{0}'@'%' IDENTIFIED BY '{1}';" -f $authUser,   $authPass
    )
    Set-Content -LiteralPath $alterFile -Value $alterLines -Encoding UTF8
    $altered = Invoke-MySql -User $adminUser -Password $adminPass -SqlFile $alterFile
    Remove-Item -LiteralPath $alterFile -Force -ErrorAction SilentlyContinue
    if ($altered.ExitCode -ne 0) { Write-Host $altered.Output; Fail "could not align the account passwords" }
    Write-Host ("      accounts ready: {0}, {1}, {2}, {3}" -f $readerUser, $writerUser, $auditUser, $authUser)

    # ------------------------------------------------ 5. first admin
    Write-Host "[5/6] Creating (or updating) your first admin account ..."
    $adminUsername = $env:QF_ADMIN_USERNAME
    $adminPassword = $env:QF_ADMIN_PASSWORD
    $appEnvPath = Join-Path (Split-Path -Parent $adminEnvPath) "app.env"
    if (-not (Test-Path -LiteralPath $appEnvPath)) { Fail ("missing app.env next to admin.env: {0}" -f $appEnvPath) }
    $appEnv = Read-EnvFile $appEnvPath
    $appSecret = Get-Value $appEnv "APP_SECRET_KEY"
    if (-not $appSecret) { Fail "app.env has no APP_SECRET_KEY (re-run the generator)" }

    # No hidden prompt: the first admin comes from QF_ADMIN_USERNAME /
    # QF_ADMIN_PASSWORD (automated dry runs only) or from first-admin.env next
    # to admin.env, which is filled in by hand and contains no other secret.
    if (-not $adminUsername -and -not $adminPassword) {
        $firstAdminPath = Resolve-RepoPath $FirstAdminEnv
        if (-not (Test-Path -LiteralPath $firstAdminPath)) {
            Fail ("missing first admin file: {0}`nCreate it with FIRST_ADMIN_USERNAME= and FIRST_ADMIN_PASSWORD= and fill both in." -f $firstAdminPath)
        }
        $firstAdmin = Read-EnvFile $firstAdminPath
        $adminUsername = Get-Value $firstAdmin "FIRST_ADMIN_USERNAME"
        $adminPassword = Get-Value $firstAdmin "FIRST_ADMIN_PASSWORD"
        if (-not $adminUsername -or -not $adminPassword) {
            Fail ("first admin file is not filled in: {0}`nSet FIRST_ADMIN_USERNAME and FIRST_ADMIN_PASSWORD, save the file, then re-run. This script never prompts for an admin account." -f $firstAdminPath)
        }
        Write-Host ("      using the first admin account from {0}" -f (Split-Path -Leaf $firstAdminPath))
    }
    if (-not $adminUsername) { Fail "an admin username is required" }
    if (-not $adminPassword) {
        Fail "an admin password is required (QF_ADMIN_PASSWORD or FIRST_ADMIN_PASSWORD in first-admin.env; create_user.py would otherwise prompt with no echo)"
    }

    $passwords = @{
        APP_SECRET_KEY            = $appSecret
        DB_HOST                   = $dbHost
        DB_PORT                   = $dbPort
        DB_NAME                   = $DatabaseName
        DB_READ_USER              = $readerUser
        DB_READ_PASSWORD          = $readerPass
        DB_WRITE_USER             = $writerUser
        DB_WRITE_PASSWORD         = $writerPass
        DB_AUDIT_USER             = $auditUser
        DB_AUDIT_PASSWORD         = $auditPass
        DB_AUTH_USER              = $authUser
        DB_AUTH_PASSWORD          = $authPass
        DB_ADMIN_USER             = $adminUser
        DB_ADMIN_PASSWORD         = $adminPass
        DB_SSL_CA                 = $caCertPath
        DB_SSL_VERIFY_IDENTITY    = "true"
    }

    $saved = @{}
    foreach ($key in $passwords.Keys) { $saved[$key] = [Environment]::GetEnvironmentVariable($key) }
    try {
        foreach ($key in $passwords.Keys) { [Environment]::SetEnvironmentVariable($key, $passwords[$key]) }

        $createArgs = @((Join-Path $RepoRoot "backend/scripts/create_user.py"), "--username", $adminUsername)
        if ($adminPassword) { $createArgs += @("--password", $adminPassword) }
        Write-Host "      (create_user.py prompts for the password with no echo if it is not set)"
        Push-Location (Join-Path $RepoRoot "backend")
        try {
            & $pythonPath @createArgs
            $createCode = $LASTEXITCODE
        } finally {
            Pop-Location
        }
        if ($createCode -ne 0) { Fail "backend/scripts/create_user.py failed (see its message above)" }
    } finally {
        foreach ($key in $saved.Keys) { [Environment]::SetEnvironmentVariable($key, $saved[$key]) }
    }

    # ------------------------------------------------ 6. verify
    Write-Host "[6/6] Verifying tables, accounts and users ..."
    $checks = New-Object System.Collections.Generic.List[object]

    function Add-Check([string]$Name, [bool]$Passed, [string]$Detail) {
        $checks.Add([pscustomobject]@{ Name = $Name; Passed = $Passed; Detail = $Detail })
    }

    $tables = Invoke-MySql -User $adminUser -Password $adminPass -Database $DatabaseName -Statement "SHOW TABLES"
    $tableNames = @($tables.Output -split "`r?`n" | Where-Object { $_ -and $_.Trim() } | ForEach-Object { $_.Trim() })
    Add-Check "tables exist" ($tableNames.Count -ge 7) ($tableNames -join ", ")

    $readerRead = Invoke-MySql -User $readerUser -Password $readerPass -Database $DatabaseName -Statement "SELECT COUNT(*) FROM customers"
    Add-Check "reader can read customers" ($readerRead.ExitCode -eq 0) ($readerRead.Output -split "`r?`n" | Select-Object -First 1)

    $readerWrite = Invoke-MySql -User $readerUser -Password $readerPass -Database $DatabaseName `
        -Statement "START TRANSACTION; INSERT INTO customers (name, email) VALUES ('readonly probe', 'readonly@example.invalid'); ROLLBACK;"
    Add-Check "reader cannot INSERT" ($readerWrite.ExitCode -ne 0) (($readerWrite.Output -split "`r?`n" | Select-Object -First 1))

    $writerRead = Invoke-MySql -User $writerUser -Password $writerPass -Database $DatabaseName `
        -Statement "SELECT COUNT(*) FROM ai_audit_logs"
    Add-Check "writer cannot read the audit log" ($writerRead.ExitCode -ne 0) (($writerRead.Output -split "`r?`n" | Select-Object -First 1))

    $writerWrite = Invoke-MySql -User $writerUser -Password $writerPass -Database $DatabaseName `
        -Statement "START TRANSACTION; INSERT INTO customers (name, email) VALUES ('write probe', 'write@example.invalid'); ROLLBACK;"
    Add-Check "writer can INSERT (rolled back)" ($writerWrite.ExitCode -eq 0) (($writerWrite.Output -split "`r?`n" | Select-Object -First 1))

    $auditRead = Invoke-MySql -User $auditUser -Password $auditPass -Database $DatabaseName `
        -Statement "SELECT COUNT(*) FROM customers"
    Add-Check "audit cannot read customers" ($auditRead.ExitCode -ne 0) (($auditRead.Output -split "`r?`n" | Select-Object -First 1))

    $auditLog = Invoke-MySql -User $auditUser -Password $auditPass -Database $DatabaseName `
        -Statement "SELECT COUNT(*) FROM ai_audit_logs"
    Add-Check "audit can read the audit log" ($auditLog.ExitCode -eq 0) (($auditLog.Output -split "`r?`n" | Select-Object -First 1))

    $authRead = Invoke-MySql -User $authUser -Password $authPass -Database $DatabaseName `
        -Statement "SELECT COUNT(*) FROM app_users"
    Add-Check "sign-up account can read app_users" ($authRead.ExitCode -eq 0) (($authRead.Output -split "`r?`n" | Select-Object -First 1))

    # A rolled-back INSERT proves the grant without leaving a row behind.
    $authWrite = Invoke-MySql -User $authUser -Password $authPass -Database $DatabaseName `
        -Statement "START TRANSACTION; INSERT INTO app_users (username, password_hash) VALUES ('signup probe', 'x'); ROLLBACK;"
    Add-Check "sign-up account can INSERT app_users (rolled back)" ($authWrite.ExitCode -eq 0) (($authWrite.Output -split "`r?`n" | Select-Object -First 1))

    $authData = Invoke-MySql -User $authUser -Password $authPass -Database $DatabaseName `
        -Statement "SELECT COUNT(*) FROM customers"
    Add-Check "sign-up account cannot read customers" ($authData.ExitCode -ne 0) (($authData.Output -split "`r?`n" | Select-Object -First 1))

    $authAudit = Invoke-MySql -User $authUser -Password $authPass -Database $DatabaseName `
        -Statement "SELECT COUNT(*) FROM ai_audit_logs"
    Add-Check "sign-up account cannot read the audit log" ($authAudit.ExitCode -ne 0) (($authAudit.Output -split "`r?`n" | Select-Object -First 1))

    $users = Invoke-MySql -User $adminUser -Password $adminPass -Database $DatabaseName `
        -Statement "SELECT username FROM app_users ORDER BY id"
    $usernames = @($users.Output -split "`r?`n" | Where-Object { $_ -and $_.Trim() } | ForEach-Object { $_.Trim() })
    $noDemo = -not ($usernames -contains "test")
    Add-Check "no 'test' demo account" $noDemo "app_users: $($usernames -join ', ')"

    $failed = @($checks | Where-Object { -not $_.Passed })
    foreach ($check in $checks) {
        $mark = if ($check.Passed) { "[ok]" } else { "[!!]" }
        $colour = if ($check.Passed) { "Green" } else { "Red" }
        Write-Host ("  {0} {1} - {2}" -f $mark, $check.Name, $check.Detail) -ForegroundColor $colour
    }

    Write-Host ""
    if ($failed.Count -gt 0) {
        Fail ("{0} verification check(s) failed. Do not deploy until these pass." -f $failed.Count)
    }
    Write-Host "All checks passed. Next: apply the Render Blueprint, add ca.pem as a Secret File, paste render-env.txt values, deploy, then scripts/smoke_test.ps1." -ForegroundColor Green
    exit 0
}
finally {
    Remove-TempFiles
}

<#
.SYNOPSIS
  Post-deploy smoke test for the QueryFlow AI API.

.DESCRIPTION
  Checks, in order:
    1. GET  /api/health                      api up, database connected
    2. sign in                               prompts for username and password (hidden)
    3. GET  /api/models                      default provider configured
    4. POST /api/chat (read)                 one real read question returns rows
    5. POST /api/chat (insert)               a preview is offered and NOT confirmed
    6. POST /api/execute-insert (bogus id)   refused, and repeated calls hit 429

  Nothing is written: the insert preview is never confirmed, and the preview id
  sent in step 6 is deliberately invalid. The password is typed with no echo and
  never printed.

.EXAMPLE
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/smoke_test.ps1 -ApiBase https://queryflow-api.onrender.com
#>
param(
    [Parameter(Mandatory = $true)][string]$ApiBase,
    [string]$RenderEnv = "deploy-secrets/render-env.txt",
    [int]$RateLimitPerMinute = 0
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not $RepoRoot) { $RepoRoot = (Get-Location).Path }

$ApiBase = $ApiBase.Trim().TrimEnd("/")
if ($ApiBase -notmatch "^https?://") { Write-Host "ApiBase must start with http:// or https://" -ForegroundColor Red; exit 1 }

if ($RateLimitPerMinute -le 0) {
    $RateLimitPerMinute = 30
    $envPath = if ([System.IO.Path]::IsPathRooted($RenderEnv)) { $RenderEnv } else { Join-Path $RepoRoot $RenderEnv }
    if (Test-Path -LiteralPath $envPath) {
        foreach ($line in Get-Content -LiteralPath $envPath -Encoding UTF8) {
            $trim = $line.Trim()
            if ($trim -match "^RATE_LIMIT_PER_MINUTE=(\d+)$" -and [int]$Matches[1] -gt 0) {
                $RateLimitPerMinute = [int]$Matches[1]
            }
        }
    }
}

function Invoke-Api {
    param(
        [string]$Method,
        [string]$Url,
        [hashtable]$Headers = @{},
        [string]$Body = ""
    )
    $request = @{
        Uri             = $Url
        Method          = $Method
        Headers         = $Headers
        UseBasicParsing = $true
        TimeoutSec      = 120
    }
    if ($Body) {
        $request["Body"] = $Body
        $request["ContentType"] = "application/json"
    }
    try {
        $response = Invoke-WebRequest @request
        return [pscustomobject]@{ StatusCode = [int]$response.StatusCode; Body = $response.Content }
    } catch {
        $webResponse = $_.Exception.Response
        if ($null -eq $webResponse) { throw }
        $status = 0
        try { $status = [int]$webResponse.StatusCode } catch { $status = 0 }
        $text = ""
        try {
            $stream = $webResponse.GetResponseStream()
            $reader = New-Object System.IO.StreamReader($stream)
            $text = $reader.ReadToEnd()
            $reader.Close()
        } catch { $text = "" }
        return [pscustomobject]@{ StatusCode = $status; Body = $text }
    }
}

function Try-ParseJson([string]$Text) {
    if (-not $Text) { return $null }
    try { return ($Text | ConvertFrom-Json) } catch { return $null }
}

$results = New-Object System.Collections.Generic.List[object]
function Report([string]$Name, [bool]$Passed, [string]$Detail) {
    $results.Add([pscustomobject]@{ Name = $Name; Passed = $Passed; Detail = $Detail })
    $mark = if ($Passed) { "[ok]" } else { "[!!]" }
    $colour = if ($Passed) { "Green" } else { "Red" }
    Write-Host ("{0} {1} - {2}" -f $mark, $Name, $Detail) -ForegroundColor $colour
}

Write-Host ("QueryFlow AI smoke test against {0}" -f $ApiBase)
Write-Host ""

# 1. health ---------------------------------------------------------------
$health = Invoke-Api -Method "GET" -Url "$ApiBase/api/health"
$healthJson = Try-ParseJson $health.Body
$dbConnected = $false
if ($healthJson -and $healthJson.database) { $dbConnected = [bool]$healthJson.database.connected }
$healthOk = ($health.StatusCode -eq 200) -and ($healthJson.status -eq "ok") -and $dbConnected
$healthDetail = "http $($health.StatusCode)"
if ($healthJson) { $healthDetail = "status=$($healthJson.status), database.connected=$dbConnected" }
Report "GET /api/health" $healthOk $healthDetail

# 2. sign in (hidden password) -------------------------------------------
# QF_SMOKE_USERNAME / QF_SMOKE_PASSWORD are only for automated dry runs.
$username = $env:QF_SMOKE_USERNAME
if (-not $username) { $username = (Read-Host "Username").Trim() }
if (-not $username) { Write-Host "A username is required." -ForegroundColor Red; exit 1 }

$password = $env:QF_SMOKE_PASSWORD
if (-not $password) {
    $securePassword = Read-Host "Password (hidden)" -AsSecureString
    $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
    try {
        $password = [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    } finally {
        [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
}

$loginBody = @{ username = $username; password = $password } | ConvertTo-Json -Compress
$login = Invoke-Api -Method "POST" -Url "$ApiBase/api/auth/login" -Body $loginBody
$loginJson = Try-ParseJson $login.Body
$token = ""
if ($loginJson -and $loginJson.token) { $token = [string]$loginJson.token }
Report "POST /api/auth/login" ($login.StatusCode -eq 200 -and $token) "http $($login.StatusCode)"
if (-not $token) {
    Write-Host "Cannot continue without a session token." -ForegroundColor Red
    exit 1
}
$authHeaders = @{ Authorization = "Bearer $token" }

# 3. models ---------------------------------------------------------------
$models = Invoke-Api -Method "GET" -Url "$ApiBase/api/models" -Headers $authHeaders
$modelsJson = Try-ParseJson $models.Body
$providerConfigured = $false
$providerId = ""
if ($modelsJson -and $modelsJson.default) {
    $providerId = [string]$modelsJson.default.provider
    $entry = @($modelsJson.providers | Where-Object { $_.id -eq $providerId })
    if ($entry.Count -gt 0) { $providerConfigured = [bool]$entry[0].configured }
}
Report "GET /api/models (provider configured)" ($models.StatusCode -eq 200 -and $providerConfigured) `
    ("default=$providerId configured=$providerConfigured")

# 4. one read question ----------------------------------------------------
$readBody = @{ message = "How many customers do we have?"; history = @() } | ConvertTo-Json -Compress
$read = Invoke-Api -Method "POST" -Url "$ApiBase/api/chat" -Headers $authHeaders -Body $readBody
$readJson = Try-ParseJson $read.Body
$rowCount = -1
if ($readJson -and $readJson.result) { $rowCount = [int]$readJson.result.row_count }
$readOk = ($read.StatusCode -eq 200) -and ($readJson.status -eq "RESULT") -and ($rowCount -ge 0)
Report "POST /api/chat (read question)" $readOk ("status=$($readJson.status), rows=$rowCount")

# 5. insert preview, deliberately NOT confirmed ---------------------------
$previewBody = @{
    message = "Add a customer named Smoke Test with email smoke.test@example.com and city Testville"
    history = @()
} | ConvertTo-Json -Compress
$preview = Invoke-Api -Method "POST" -Url "$ApiBase/api/chat" -Headers $authHeaders -Body $previewBody
$previewJson = Try-ParseJson $preview.Body
$previewId = ""
if ($previewJson -and $previewJson.preview) { $previewId = [string]$previewJson.preview.preview_id }
$previewOk = ($previewJson -and $previewJson.status -eq "INSERT_PREVIEW" -and $previewId)
$previewStatus = if ($previewJson) { $previewJson.status } else { "unparsed" }
Report "POST /api/chat (insert preview, not confirmed)" $previewOk ("status=$previewStatus, preview_id=$([bool]$previewId)")

# 6. insert without a valid preview is refused, then the rate limit trips --
$bogusBody = @{
    preview_id      = "smoke-test-preview-id-000000"
    target_table    = "customers"
    values          = @{}
    idempotency_key = "smoke-test-idempotency-0001"
} | ConvertTo-Json -Compress
$bogus = Invoke-Api -Method "POST" -Url "$ApiBase/api/execute-insert" -Headers $authHeaders -Body $bogusBody
Report "POST /api/execute-insert (bogus preview refused)" `
    ($bogus.StatusCode -eq 410 -or $bogus.StatusCode -eq 403) ("http $($bogus.StatusCode)")

$attempts = $RateLimitPerMinute + 5
$limited = $false
$lastStatus = 0
for ($i = 0; $i -lt $attempts; $i++) {
    $response = Invoke-Api -Method "POST" -Url "$ApiBase/api/execute-insert" -Headers $authHeaders -Body $bogusBody
    $lastStatus = $response.StatusCode
    if ($response.StatusCode -eq 429) {
        $errorJson = Try-ParseJson $response.Body
        if (-not $errorJson -or $errorJson.error.code -eq "RATE_LIMITED") { $limited = $true; break }
    }
}
Report "Rate limit returns 429" $limited ("$attempts attempts, last http $lastStatus")

Write-Host ""
$failed = @($results | Where-Object { -not $_.Passed })
Write-Host ("{0} of {1} checks passed." -f ($results.Count - $failed.Count), $results.Count)
if ($failed.Count -gt 0) {
    Write-Host "Failed: $((@($failed | ForEach-Object { $_.Name })) -join '; ')" -ForegroundColor Red
    exit 1
}
Write-Host "Smoke test passed." -ForegroundColor Green
exit 0

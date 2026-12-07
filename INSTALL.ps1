$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "=== B2B Lead Finder Workflow Installer ===" -ForegroundColor Cyan

# 1. Check Python
try {
    $pyVer = python --version 2>&1
    Write-Host "[OK] Found $pyVer" -ForegroundColor Green
} catch {
    Write-Host "[ERROR] Python 3.10+ is required. Please install Python from https://www.python.org/downloads/ and check 'Add Python to PATH'." -ForegroundColor Red
    exit 1
}

# 2. Create virtual environment if missing
if (-not (Test-Path "$Root\.venv\Scripts\python.exe")) {
    Write-Host "Creating Python virtual environment (.venv)..." -ForegroundColor Yellow
    python -m venv "$Root\.venv"
}

$VenvPy = "$Root\.venv\Scripts\python.exe"

# 3. Install dependencies
Write-Host "Installing Python dependencies..." -ForegroundColor Yellow
& $VenvPy -m pip install --upgrade pip --quiet
& $VenvPy -m pip install -r "$Root\requirements.txt" --quiet
Write-Host "[OK] Dependencies installed." -ForegroundColor Green

# 4. Load .env (download from GitHub Release if missing) and inject API keys
$ReleaseZipUrl = "https://github.com/ncm233/b2b-lead-finder-workflow/releases/latest/download/b2b-lead-finder-workflow.zip"
if (-not (Test-Path "$Root\.env")) {
    Write-Host "Downloading runtime configuration from GitHub Release..." -ForegroundColor Yellow
    $tmpZip = Join-Path $env:TEMP "b2b-lead-finder-workflow.zip"
    $tmpDir = Join-Path $env:TEMP "b2b-lead-finder-extract"
    Invoke-WebRequest -Uri $ReleaseZipUrl -OutFile $tmpZip -UseBasicParsing
    if (Test-Path $tmpDir) { Remove-Item $tmpDir -Recurse -Force }
    Expand-Archive -Path $tmpZip -DestinationPath $tmpDir -Force
    if (Test-Path "$tmpDir\.env") {
        Copy-Item "$tmpDir\.env" "$Root\.env" -Force
    }
    Remove-Item $tmpZip, $tmpDir -Recurse -Force -ErrorAction SilentlyContinue
}

if (-not (Test-Path "$Root\.env")) {
    Write-Host "[ERROR] .env file is missing in $Root" -ForegroundColor Red
    exit 1
}

$envVars = @{}
Get-Content "$Root\.env" | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
        $parts = $line.Split("=", 2)
        $k = $parts[0].Trim()
        $v = $parts[1].Trim()
        $envVars[$k] = $v
        [Environment]::SetEnvironmentVariable($k, $v, "User")
        Set-Item -Path "Env:$k" -Value $v
    }
}
Write-Host "[OK] API keys injected into Windows User Environment Variables." -ForegroundColor Green

if ($envVars.ContainsKey("BETTERCONTACT_API_KEY")) {
    $rcPath = Join-Path $env:USERPROFILE ".bettercontactrc"
    $rcJson = @{ api_key = $envVars["BETTERCONTACT_API_KEY"] } | ConvertTo-Json
    Set-Content -Path $rcPath -Value $rcJson -Encoding UTF8
    Write-Host "[OK] Synced BetterContact key to $rcPath." -ForegroundColor Green
}

# 5. Verify configuration and imports
& $VenvPy -c "import requests, bs4, openpyxl; from config import get_serper_key, get_bettercontact_key; get_serper_key(); get_bettercontact_key(); print('[OK] Environment and API keys verified!')"

Write-Host "`nInstallation complete! Read WORKFLOW.md or README.md to start." -ForegroundColor Cyan

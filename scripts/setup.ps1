# Create .venv and install the pinned dependencies (Windows PowerShell).
# Usage: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
#        powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Python "py -3.11"
#        powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Python "C:\Python312\python.exe"
param(
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    $candidates = @()
    if ($Python) { $candidates += ,$Python } else { $candidates += "py -3.12", "py -3.11", "python" }
    $pyExe = $null; $pyArgs = @()
    foreach ($candidate in $candidates) {
        $parts = $candidate -split '\s+(?=-)'
        $exe = $parts[0].Trim('"')
        $rest = @($parts | Select-Object -Skip 1)
        if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
        $ok = $false
        try {
            $ErrorActionPreference = "Continue"
            & $exe @rest -c "import sys; assert sys.version_info >= (3, 11)" 2>$null | Out-Null
            $ok = ($LASTEXITCODE -eq 0)
        } catch { $ok = $false } finally { $ErrorActionPreference = "Stop" }
        if ($ok) { $pyExe = $exe; $pyArgs = $rest; break }
    }
    if (-not $pyExe) { throw "No Python 3.11+ found. Install Python 3.12 from python.org, or pass -Python `"py -3.11`" or a full path to python.exe." }
    Write-Host ("Using " + (& $pyExe @pyArgs --version))

    if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
        & $pyExe @pyArgs -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed." }
    }
    $projectPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
    & $projectPython -c "import sys; assert sys.version_info >= (3, 11)"
    if ($LASTEXITCODE -ne 0) { throw "The existing .venv needs Python 3.11+. Delete .venv and rerun." }

    New-Item -ItemType Directory -Force -Path (Join-Path $projectRoot 'artifacts\local') | Out-Null
    $installLog = Join-Path $projectRoot 'artifacts\local\pip-install.log'
    & $projectPython -m pip install -r requirements.txt --disable-pip-version-check --log $installLog
    if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed. Full output: $installLog" }
    & $projectPython -m pip check
    if ($LASTEXITCODE -ne 0) { throw "Installed dependencies conflict." }
    & $projectPython scripts/check_environment.py --output artifacts/local/environment.json
    if ($LASTEXITCODE -ne 0) { throw "Environment check failed; inspect artifacts/local/environment.json." }

    Write-Host ""
    Write-Host "Setup complete. Activate with:  .\.venv\Scripts\Activate.ps1"
} finally {
    Pop-Location
}

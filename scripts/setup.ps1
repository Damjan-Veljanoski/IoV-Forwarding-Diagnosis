param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    & $Python -c "import sys; assert sys.version_info >= (3, 11), 'Use Python 3.11 or newer'"
    if ($LASTEXITCODE -ne 0) { throw "Choose a Python 3.11+ executable with -Python." }
    if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
        & $Python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed." }
    }
    $projectPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
    & $projectPython -c "import sys; assert sys.version_info >= (3, 11)"
    if ($LASTEXITCODE -ne 0) { throw "The existing .venv needs Python 3.11+." }
    $requirements = 'requirements.in'
    if (Test-Path -LiteralPath 'requirements.txt') { $requirements = 'requirements.txt' }
    $installLog = Join-Path $projectRoot 'artifacts\local\pip-install.log'
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $installLog) | Out-Null
    & $projectPython -m pip install -r $requirements --disable-pip-version-check --log $installLog
    if ($LASTEXITCODE -ne 0) {
        throw "Dependency installation failed. The full resolver output is in $installLog. Look for 'The conflict is caused by' and the preceding package constraints."
    }
    & $projectPython -m pip check
    if ($LASTEXITCODE -ne 0) { throw "Installed dependencies conflict." }
    $resolved = & $projectPython -m pip freeze
    if ($LASTEXITCODE -ne 0) { throw "Could not record resolved dependency versions." }
    # UTF-8 without BOM is consistent across Windows PowerShell and PowerShell 7.
    [IO.File]::WriteAllLines((Join-Path $projectRoot 'requirements.txt'), [string[]]$resolved)
    & $projectPython scripts/check_environment.py --output artifacts/local/environment.json
    if ($LASTEXITCODE -ne 0) { throw "Environment check failed; inspect artifacts/local/environment.json." }
} finally {
    Pop-Location
}

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Error "Virtual environment not found: $python"
    Write-Error "Create it with: python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -e ."
    exit 1
}

& $python -m garmin_ssf @args
exit $LASTEXITCODE

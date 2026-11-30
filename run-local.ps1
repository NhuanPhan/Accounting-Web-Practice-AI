param(
    [ValidateRange(1024, 65535)][int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        $launcher = Get-Command py.exe, python.exe -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $launcher) {
            throw 'Install Python 3.11 or newer and add it to PATH, then run this script again.'
        }
        & $launcher.Source -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Creating the Python virtual environment failed.' }
    }
    & $python -m pip install --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Installing project dependencies failed.' }
    if (-not $env:ACCOUNTING_DATA_DIR) {
        $env:ACCOUNTING_DATA_DIR = Join-Path $env:LOCALAPPDATA 'AccountingWebPracticeAI/data'
    }
    & $python manage.py migrate
    if ($LASTEXITCODE -ne 0) { throw 'Applying database migrations failed.' }
    Write-Output "Open http://127.0.0.1:$Port to create a workspace."
    & $python manage.py runserver "127.0.0.1:$Port"
    if ($LASTEXITCODE -ne 0) { throw 'Starting the development server failed.' }
} finally {
    Pop-Location
}

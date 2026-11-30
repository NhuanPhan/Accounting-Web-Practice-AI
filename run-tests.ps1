param(
    [switch]$Browser,
    [string]$PythonExecutable,
    [string]$BrowserChannel
)

$ErrorActionPreference = 'Stop'
$previousTestPython = $env:SMARTLEDGER_TEST_PYTHON
$previousBrowserChannel = $env:SMARTLEDGER_TEST_BROWSER_CHANNEL
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = $PythonExecutable
    if (-not $python) {
        $python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
        if (-not (Test-Path -LiteralPath $python)) {
            $launcher = Get-Command py.exe, python.exe -ErrorAction SilentlyContinue | Select-Object -First 1
            if (-not $launcher) { throw 'Install Python or pass -PythonExecutable.' }
            $python = $launcher.Source
        }
    }
    & $python manage.py test --settings=tests.settings
    if ($LASTEXITCODE -ne 0) { throw 'Django tests failed.' }
    if ($Browser) {
        $node = Get-Command node.exe -ErrorAction Stop
        $env:SMARTLEDGER_TEST_PYTHON = $python
        if ($BrowserChannel) { $env:SMARTLEDGER_TEST_BROWSER_CHANNEL = $BrowserChannel }
        & $node.Source --test tests/browser/smartledger.test.cjs
        if ($LASTEXITCODE -ne 0) { throw 'Browser tests failed.' }
    }
} finally {
    $env:SMARTLEDGER_TEST_PYTHON = $previousTestPython
    $env:SMARTLEDGER_TEST_BROWSER_CHANNEL = $previousBrowserChannel
    Pop-Location
}

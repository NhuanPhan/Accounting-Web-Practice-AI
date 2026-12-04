param(
    [switch]$Browser,
    [switch]$DeploymentEvidence,
    [string]$PythonExecutable,
    [string]$BrowserChannel,
    [string]$EvidenceDir
)

$ErrorActionPreference = 'Stop'
$previousTestPython = $env:SMARTLEDGER_TEST_PYTHON
$previousBrowserChannel = $env:SMARTLEDGER_TEST_BROWSER_CHANNEL
$previousEvidenceDir = $env:SMARTLEDGER_TEST_EVIDENCE_DIR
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
    if ($DeploymentEvidence) {
        if ($BrowserChannel) { $env:SMARTLEDGER_TEST_BROWSER_CHANNEL = $BrowserChannel }
        $arguments = @('-m', 'automation.deployment_evidence')
        if ($EvidenceDir) { $arguments += @('--output-root', $EvidenceDir) }
        & $python @arguments
        if ($LASTEXITCODE -ne 0) { throw 'Deployment evidence checks failed. Review execution.log.' }
        return
    }
    & $python manage.py test automation.django --settings=automation.settings
    if ($LASTEXITCODE -ne 0) { throw 'Django tests failed.' }
    if ($Browser -or $EvidenceDir) {
        $node = Get-Command node.exe -ErrorAction Stop
        $env:SMARTLEDGER_TEST_PYTHON = $python
        if ($BrowserChannel) { $env:SMARTLEDGER_TEST_BROWSER_CHANNEL = $BrowserChannel }
        if ($EvidenceDir) { $env:SMARTLEDGER_TEST_EVIDENCE_DIR = $EvidenceDir }
        & $node.Source --test --test-concurrency=1 'automation/browser/suites/**/*.test.cjs'
        if ($LASTEXITCODE -ne 0) { throw 'Browser tests failed.' }
    }
} finally {
    $env:SMARTLEDGER_TEST_PYTHON = $previousTestPython
    $env:SMARTLEDGER_TEST_BROWSER_CHANNEL = $previousBrowserChannel
    $env:SMARTLEDGER_TEST_EVIDENCE_DIR = $previousEvidenceDir
    Pop-Location
}

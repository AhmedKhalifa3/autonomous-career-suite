# ==============================================================================
# Autonomous Career Suite installer for Windows.
#
#   powershell -ExecutionPolicy Bypass -File .\install.ps1
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 --help
#
# Finds a Python 3.10+ on this machine and runs install.py with it.
# Set $env:PYTHON to a python.exe path to choose the interpreter yourself.
# ==============================================================================
$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot

function Test-Python([string[]]$Command) {
    try {
        $exe = $Command[0]
        $rest = @()
        if ($Command.Length -gt 1) { $rest = $Command[1..($Command.Length - 1)] }
        & $exe @rest -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

$candidates = @()
if ($env:PYTHON) { $candidates += , @($env:PYTHON) }
if (Get-Command py -ErrorAction SilentlyContinue) {
    foreach ($v in @('3.12', '3.13', '3.11', '3.10', '3.14', '3')) { $candidates += , @('py', "-$v") }
}
foreach ($name in @('python', 'python3')) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    # Skip the Microsoft Store stub, which opens the Store instead of running Python.
    if ($cmd -and $cmd.Source -notlike '*\WindowsApps\*') { $candidates += , @($cmd.Source) }
}

$python = $null
foreach ($c in $candidates) {
    if (Test-Python $c) { $python = $c; break }
}

if (-not $python) {
    Write-Host "ERROR: The Autonomous Career Suite needs Python 3.10 or newer, and none was found." -ForegroundColor Red
    Write-Host ""
    Write-Host "Install one, then run install.ps1 again:"
    Write-Host "    winget install Python.Python.3.12"
    Write-Host "or download the installer from https://www.python.org/downloads/"
    exit 1
}

$exe = $python[0]
$rest = @()
if ($python.Length -gt 1) { $rest = $python[1..($python.Length - 1)] }
& $exe @rest install.py @args
exit $LASTEXITCODE

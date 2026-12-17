<#
.SYNOPSIS
    Sets up Primo on Windows: finds Python 3.11 or newer, creates the .venv
    environment and installs the exact packages pinned in requirements.txt.

.DESCRIPTION
    Run it from PowerShell in the primo folder (the one with requirements.txt):

        powershell -ExecutionPolicy Bypass -File .\install.ps1

      -ExecutionPolicy Bypass  lets this one script run even though Windows
                               blocks unsigned scripts by default. It only
                               applies to this run and changes no settings.
      -File .\install.ps1      the script to run.

    It is safe to run again: an existing .venv is reused and pip only installs
    what is missing or different.

.PARAMETER Recreate
    Delete .venv first and build it from scratch. Use this if the environment
    is broken or was made with an older Python.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\install.ps1 -Recreate
#>
[CmdletBinding()]
param(
    [switch]$Recreate
)

$ErrorActionPreference = 'Stop'
$MinVersion = [version]'3.11'

# Work in the folder this script is in, wherever it was started from.
Set-Location -LiteralPath $PSScriptRoot

function Write-Step([string]$Text) { Write-Host "==> $Text" -ForegroundColor Cyan }

# Runs a program with its output hidden and returns its exit code. Windows PowerShell 5.1
# turns hidden error output into a script-stopping error, so this relaxes that while it runs.
function Test-Exit([string]$Exe, [string[]]$Arguments) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $Exe @Arguments 2>$null | Out-Null; return $LASTEXITCODE }
    catch { return 1 }
    finally { $ErrorActionPreference = $old }
}

if (-not (Test-Path -LiteralPath 'requirements.txt')) {
    throw "requirements.txt isn't next to this script. Run install.ps1 from the primo folder."
}

# ---------- Find Python 3.11+ ----------
# Asks a Python for its version. Returns $null if it isn't there or doesn't run
# (including the Microsoft Store placeholder that only opens the Store).
function Get-PythonVersion([string]$Exe, [string[]]$PyArgs) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $out = & $Exe @PyArgs -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) { return [version]([string]($out | Select-Object -Last 1)).Trim() }
    } catch { }
    finally { $ErrorActionPreference = $old }
    return $null
}

function Find-Python {
    $candidates = @()
    # The "py" launcher comes with the python.org installer and can pick a version.
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in '-3.14', '-3.13', '-3.12', '-3.11', '-3') {
            $candidates += , @('py', @($v))
        }
    }
    foreach ($name in 'python', 'python3') {
        if (Get-Command $name -ErrorAction SilentlyContinue) { $candidates += , @($name, @()) }
    }
    foreach ($c in $candidates) {
        $ver = Get-PythonVersion $c[0] $c[1]
        if ($ver -and $ver -ge $MinVersion) {
            return [pscustomobject]@{ Exe = $c[0]; Args = [string[]]$c[1]; Version = $ver }
        }
    }
    return $null
}

$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'

if ($Recreate -and (Test-Path -LiteralPath '.venv')) {
    Write-Step 'Removing the old .venv'
    Remove-Item -LiteralPath '.venv' -Recurse -Force
}

if (Test-Path -LiteralPath $venvPython) {
    $ver = Get-PythonVersion $venvPython @()
    if (-not $ver -or $ver -lt $MinVersion) {
        throw ".venv exists but its Python ($ver) is missing or older than $MinVersion. Run again with -Recreate."
    }
    Write-Step "Using the existing .venv (Python $ver)"
} else {
    if (Test-Path -LiteralPath '.venv') {
        throw ".venv exists but has no Scripts\python.exe (it may have been made on a Mac or Linux). Run again with -Recreate."
    }
    Write-Step "Looking for Python $MinVersion or newer"
    $py = Find-Python
    if (-not $py) {
        Write-Host ''
        Write-Host "Python $MinVersion or newer wasn't found." -ForegroundColor Yellow
        Write-Host 'Install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH"),'
        Write-Host 'or run:  winget install Python.Python.3.12'
        Write-Host 'Then open a new PowerShell window and run this script again.'
        Write-Host 'Or skip Python entirely and use Docker (see "Run with Docker" in README.md).'
        exit 1
    }
    $shown = (@($py.Exe) + $py.Args) -join ' '
    Write-Step "Creating .venv with Python $($py.Version) ($shown)"
    # -m venv: Python's built-in tool that makes an isolated environment in .venv
    & $py.Exe @($py.Args) -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Creating .venv failed.' }
}

# ---------- Install the packages ----------
Write-Step 'Installing packages from requirements.txt (the first time takes a minute or two)'
# -m pip            run the environment's own pip
# --require-hashes  refuse any file whose checksum doesn't match requirements.txt
# -r                install every package listed in that file
& $venvPython -m pip install --disable-pip-version-check --require-hashes -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'pip install failed (see the messages above).' }

Write-Step 'Checking that Primo loads'
if ((Test-Exit $venvPython @('-c', 'import labelapp.app')) -ne 0) {
    & $venvPython -c "import labelapp.app"
    throw "The packages installed, but Primo didn't load (see the error above)."
}

# ---------- USB (optional) ----------
# Wi-Fi printing needs nothing more. USB also needs libusb-1.0.dll, which pip doesn't provide.
$usbCheck = 'import sys, usb.backend.libusb1 as b; sys.exit(0 if b.get_backend() else 1)'
$usbReady = ((Test-Exit $venvPython @('-c', $usbCheck)) -eq 0)

Write-Host ''
Write-Host 'Primo is installed.' -ForegroundColor Green
Write-Host ''
Write-Host 'Start it with:'
Write-Host '    .\.venv\Scripts\python.exe -m labelapp'
Write-Host 'It opens http://localhost:8000 in your browser. Press Ctrl+C in this window to stop it.'
Write-Host ''
if (-not $usbReady) {
    Write-Host 'Wi-Fi printing is ready. USB printing is not set up yet:' -ForegroundColor Yellow
    Write-Host '  1. Download libusb from https://libusb.info (Downloads > Latest Windows Binaries), open the'
    Write-Host '     archive and copy the 64-bit libusb-1.0.dll (in a folder named MS64 or MinGW64) into'
    Write-Host '     C:\Windows\System32 (Windows asks for administrator permission). Then run this script'
    Write-Host '     again to check.'
    Write-Host '  2. Switch the printer to the WinUSB driver with Zadig (see instructions\connect-printer-and-security.md).'
}

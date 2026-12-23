# Sets up everything Jarvis needs. Safe to run again.
# Python, libraries and models go in %USERPROFILE%\.jarvis (short path, survives moving this folder).
$ErrorActionPreference = 'Stop'
$jarvisHome = Join-Path $env:USERPROFILE '.jarvis'
New-Item -ItemType Directory -Force $jarvisHome | Out-Null

$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) {
    # uv installs Python and the libraries. This is its official installer, kept inside the .jarvis folder.
    $uv = "$jarvisHome\bin\uv.exe"
    if (-not (Test-Path $uv)) {
        $env:UV_INSTALL_DIR = "$jarvisHome\bin"
        $env:UV_NO_MODIFY_PATH = '1'
        [Net.ServicePointManager]::SecurityProtocol = 'Tls12'
        Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
    }
}

$env:UV_PYTHON_INSTALL_DIR = "$jarvisHome\python"
$env:UV_CACHE_DIR = "$jarvisHome\uv-cache"
$env:UV_PYTHON_PREFERENCE = 'only-managed'
$env:UV_PROJECT_ENVIRONMENT = "$jarvisHome\venv"
& $uv sync --project $PSScriptRoot
if ($LASTEXITCODE) { throw 'Installing the libraries failed.' }

Push-Location $PSScriptRoot
try { & "$jarvisHome\venv\Scripts\python.exe" -m jarvis.download } finally { Pop-Location }
if ($LASTEXITCODE) { throw 'Downloading the models failed.' }
Write-Host 'Setup finished.'

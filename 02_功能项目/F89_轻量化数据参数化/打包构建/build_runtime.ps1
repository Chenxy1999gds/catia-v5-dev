[CmdletBinding()]
param([switch]$Clean)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (!(Test-Path -LiteralPath $python -PathType Leaf)) { throw "Missing project .venv" }
$work = Join-Path ([IO.Path]::GetTempPath()) "F89_pyinstaller_build"
$env:PYINSTALLER_CONFIG_DIR = Join-Path $work "config"
$env:PIP_CACHE_DIR = Join-Path $work "pip"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONUTF8 = "1"
$dist = Join-Path $root "runtime"
Push-Location $root
try {
    & $python -m pip install --disable-pip-version-check --no-compile -r "$root\源码\requirements.txt" -r "$PSScriptRoot\requirements-build.txt"
    if ($LASTEXITCODE) { throw "Dependency installation failed" }
    & $python -m pip check
    if ($LASTEXITCODE) { throw "Dependency check failed" }
    $flags = @("--noconfirm", "--distpath", $dist, "--workpath", "$work\build")
    if ($Clean) { $flags += "--clean" }
    & $python -m PyInstaller @flags "$PSScriptRoot\F89_Engine.spec"
    if ($LASTEXITCODE) { throw "PyInstaller failed" }
    $result = & "$dist\F89_Engine\F89_Engine.exe" --self-check
    if ($LASTEXITCODE) { throw "Frozen self-check failed" }
    $check = $result | ConvertFrom-Json
    if (!$check.frozen -or !$check.bridge_exists -or $check.version -ne 'v0.3') { throw "Invalid frozen engine" }
    foreach ($pin in (Get-Content -LiteralPath "$root\源码\requirements.txt")) {
        if ($pin -match '^(.+)==(.+)$' -and $check.libraries.($Matches[1]) -ne $Matches[2]) { throw "Bad runtime pin $pin" }
    }
    $result
} finally {
    Pop-Location
}

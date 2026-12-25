[CmdletBinding()]
param([switch]$Clean)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
if (!(Test-Path -LiteralPath $py)) { throw "Create the private Python 3.12 x64 .venv first" }
$env:PYTHONNOUSERSITE = "1"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONUTF8 = "1"
$work = Join-Path ([IO.Path]::GetTempPath()) "F62_pyinstaller_build"
$env:PYINSTALLER_CONFIG_DIR = Join-Path $work "config"
$dist = Join-Path $root "runtime"
$req = Join-Path $root "源码\requirements.txt"
$tools = Join-Path $PSScriptRoot "requirements-build.txt"
& $py -I -c "import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 and sys.prefix!=sys.base_prefix"
if ($LASTEXITCODE) { throw "Wrong Python environment" }
& $py -I -m pip install --no-compile --disable-pip-version-check -r $req -r $tools
if ($LASTEXITCODE) { throw "Install failed" }
& $py -I -m pip check
if ($LASTEXITCODE) { throw "pip check failed" }
$flags = @("--noconfirm","--distpath",$dist,"--workpath","$work\build")
if ($Clean) { $flags += "--clean" }
& $py -I -m PyInstaller @flags "$PSScriptRoot\F62_Engine.spec"
if ($LASTEXITCODE) { throw "PyInstaller failed" }
if (Get-ChildItem -LiteralPath $dist -Recurse -File | Where-Object Extension -In ".py",".chm") { throw "Source or CHM leaked" }
$exe = "$dist\F62_Engine\F62_Engine.exe"
$result = & $exe --self-check
if ($LASTEXITCODE) { throw "Frozen self-check failed" }
$result
$check = $result | ConvertFrom-Json
$hash = (Get-FileHash -LiteralPath "$root\源码\F62_CatiaBridge.CATScript").Hash
if (!$check.frozen -or !$check.bridge_exists -or $check.version -ne "v0.1" -or
    $check.bridge_sha256 -ne $hash -or $check.forbidden_loaded -isnot [array] -or
    $check.forbidden_loaded.Count -ne 0 -or !$check.capabilities.normal -or !$check.capabilities.charts) { throw "Bad frozen engine" }
foreach ($line in (Get-Content -LiteralPath $req)) {
    if ($line -notmatch '^([a-zA-Z0-9_-]+)==(.+)$' -or $check.libraries.($Matches[1]) -ne $Matches[2]) { throw "Bad pin $line" }
}
Get-FileHash -LiteralPath $exe

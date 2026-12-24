[CmdletBinding()]
param([switch]$Clean)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (!(Test-Path -LiteralPath $python -PathType Leaf)) { throw "Missing project .venv" }
$work = Join-Path ([IO.Path]::GetTempPath()) "F88_pyinstaller_build"
$env:PYINSTALLER_CONFIG_DIR = Join-Path $work "config"
$env:PIP_CACHE_DIR = Join-Path $work "pip"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONUTF8 = "1"
$env:PYTHONNOUSERSITE = "1"
$env:F88_BRIDGE_DIR = $null
$dist = Join-Path $root "runtime"
$requirements = Join-Path $root "源码\requirements.txt"
$tools = Join-Path $PSScriptRoot "requirements-build.txt"
$kernelHash = "B57A4CE184524F7C1229304B4AFDC3B554633C7D59FB6151FF9FA9E8A05EAE85"
Push-Location $root
try {
    if ((Get-FileHash -LiteralPath "$root\源码\F88_AutoBoundingBox.CATScript").Hash -ne $kernelHash) { throw "Kernel mismatch" }
    # Isolate the project interpreter's inherited Anaconda packages from pip check.
    $stage = Join-Path $work "env"
    & $python -I -m venv $stage
    if ($LASTEXITCODE) { throw "Could not create the isolated build environment" }
    $builder = Join-Path $stage "Scripts\python.exe"
    # On B33, 305.1 is a conda build. Carry its original binaries and metadata
    # into the private environment. pip remains responsible for verifying the pin.
    $seed = @"
from importlib.metadata import distribution, PackageNotFoundError
from pathlib import Path
import shutil, sys
try:
    dist = distribution("pywin32")
except PackageNotFoundError:
    sys.exit(0)
if dist.version != "305.1":
    sys.exit(0)
src = Path(dist.locate_file(""))
dest = Path(sys.argv[1]) / "Lib/site-packages"
for name in ["pythoncom.py", "pywin32.pth", "pywin32.version.txt", "pywin32_bootstrap.py",
             "win32", "win32com", "win32comext", "pywin32_system32", "Pythonwin",
             "adodbapi", "isapi", *[p.name for p in src.glob("pywin32-305.1*info")]]:
    p = src / name
    if p.is_dir():
        shutil.copytree(p, dest/name, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "gen_py"))
    elif p.is_file():
        shutil.copyfile(p, dest/name)
"@
    $seed | & $python -B - $stage
    if ($LASTEXITCODE) { throw "Could not stage pywin32" }
    & $builder -I -m pip install --disable-pip-version-check --no-compile -r $requirements -r $tools
    if ($LASTEXITCODE) { throw "Dependency installation failed" }
    & $builder -I -m pip check
    if ($LASTEXITCODE) { throw "Dependency check failed" }
    & $builder -I -c "from importlib.metadata import version; import pythoncom, win32com.client; from scipy.spatial import ConvexHull; print(ConvexHull([[0,0],[1,0],[0,1]]).volume); print([(k, version(k)) for k in ('pyinstaller','pyinstaller-hooks-contrib','numpy','scipy','pywin32')])"
    if ($LASTEXITCODE) { throw "Build dependencies unavailable" }
    $flags = @("--noconfirm", "--distpath", $dist, "--workpath", "$work\build")
    if ($Clean) { $flags += "--clean" }
    & $builder -I -m PyInstaller @flags "$PSScriptRoot\F88_Engine.spec"
    if ($LASTEXITCODE) { throw "PyInstaller failed" }
    $result = & "$dist\F88_Engine\F88_Engine.exe" --self-check
    $result
    if ($LASTEXITCODE) { throw "Frozen self-check failed" }
    $check = $result | ConvertFrom-Json
    if ($check.frozen -ne $true -or $check.bridge_exists -ne $true -or $check.version -ne 'v0.6' -or
        $check.bridge_sha256 -ne $kernelHash -or $check.forbidden_loaded -isnot [array] -or
        $check.forbidden_loaded.Count -ne 0 -or !$check.capabilities.ConvexHull -or
        !$check.capabilities.pythoncom -or !$check.capabilities.win32com) { throw "Invalid frozen engine" }
    if (Get-ChildItem -LiteralPath "$dist\F88_Engine" -Filter "*.py" -File -Recurse) { throw "Unexpected Python source in runtime" }
    foreach ($pin in (Get-Content -LiteralPath $requirements)) {
        if ($pin -notmatch '^([a-zA-Z0-9_-]+)==(.+)$' -or $check.libraries.($Matches[1]) -ne $Matches[2]) {
            throw "Bad runtime pin $pin"
        }
    }
} finally {
    Pop-Location
}

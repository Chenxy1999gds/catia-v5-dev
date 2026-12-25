[CmdletBinding()]
param([switch]$Clean)
$ErrorActionPreference = 'Stop'
$SCRIPT_VERSION = "v0.1"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
    python -m venv "$root\.venv"
    if ($LASTEXITCODE) { throw "venv creation failed" }
}
& $python -c "import struct,sys;assert struct.calcsize('P')==8 and sys.prefix!=sys.base_prefix"
if ($LASTEXITCODE) {throw "Requires a project x64 venv"}
& $python -m pip --isolated install --disable-pip-version-check --timeout 20 --retries 2 --no-compile -r "$root\源码\requirements.txt" -r "$PSScriptRoot\requirements-build.txt"
if ($LASTEXITCODE) { throw "pip install failed" }
& $python -m pip check
if ($LASTEXITCODE) { throw "pip check failed" }
$flags = @("--noconfirm", "--distpath", "$root\runtime", "--workpath", "$root\build")
if ($Clean) { $flags += "--clean" }
& $python -m PyInstaller @flags "$PSScriptRoot\F72_Engine.spec"
if ($LASTEXITCODE) { throw "PyInstaller failed" }
$result = & "$root\runtime\F72_Engine\F72_Engine.exe" --self-check
if ($LASTEXITCODE) { throw "Self-check failed" }
$check = $result | ConvertFrom-Json
$bridge = "$root\源码\F72_CatiaBridge.CATScript"
if (!$check.frozen -or !$check.bridge_exists -or $check.version -ne $SCRIPT_VERSION -or
    $check.bridge_path -ne $bridge -or $check.bridge_sha256 -ne (Get-FileHash -LiteralPath $bridge).Hash -or
    "pywin32==$($check.libraries.pywin32)" -ne (Get-Content -LiteralPath "$root\源码\requirements.txt")) { throw "Invalid frozen runtime" }
$result
& $python "$PSScriptRoot\portable_zip.py"
if ($LASTEXITCODE) { throw "ZIP verification failed" }

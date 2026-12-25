[CmdletBinding()]
param([switch]$ZipOnly)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    $env:PYTHONUTF8 = "1"
    $py = ".venv\Scripts\python.exe"
    if (!(Test-Path $py)) {
        python -m venv .venv
        if ($LASTEXITCODE) {throw "venv"}
    }
    if (!$ZipOnly) {
        & $py -m pip install --disable-pip-version-check -r "源码\requirements.txt" -r "$PSScriptRoot\requirements-build.txt"
        if ($LASTEXITCODE) {throw "dependencies"}
        & $py -m PyInstaller --noconfirm --distpath runtime --workpath build "$PSScriptRoot\F94_Engine.spec"
        if ($LASTEXITCODE) {throw "build"}
    }
    $checkFile = [IO.Path]::GetTempFileName()
    try {
        & ".\runtime\F94_Engine\F94_Engine.exe" --self-check --json $checkFile
        if ($LASTEXITCODE) {throw "self-check"}
        $probe = [IO.File]::ReadAllText($checkFile, [Text.Encoding]::UTF8)
        $info = $probe | ConvertFrom-Json
    } finally {
        Remove-Item -LiteralPath $checkFile
    }
    if (!$info.ok -or !$info.frozen -or $info.version -ne 'v0.5') {throw "Unexpected F94 engine version"}
    if (($info.profiles -join ',') -ne 'default,min-deviation') {throw "Missing F94 profile"}
    $scripts = @("F94_CurveFairing.CATScript","F94_CurveFairing_MinDeviation.CATScript","F94_CatiaBridge.CATScript")
    foreach ($script in $scripts) {
        if (!(Test-Path -LiteralPath (Join-Path "源码" $script) -PathType Leaf)) {throw "Missing $script"}
    }
    $probe
    & $py -c "import zipfile,pathlib; P=pathlib.Path; z=zipfile.ZipFile('打包构建/F94_v0.5_免安装.zip','w',zipfile.ZIP_DEFLATED); z.write('README.md'); [z.write(f,f.name) for f in P('源码').glob('F94_*.CATScript')]; [z.write(f) for f in sorted(P('runtime/F94_Engine').rglob('*')) if f.is_file()]; z.close()"
    if ($LASTEXITCODE) {throw "zip"}
} finally {
    Pop-Location
}

# F89 v0.3 复验步骤

在项目根目录用 PowerShell 执行。使用可见的独立 B33 SP4 测试会话，先确认没有其他自动任务切换窗口。按顺序串行执行。所有测试输入、保存副本、模拟用户配置和取图均位于新建的系统临时目录。不要把项目的只读样件路径直接传给 CATIA。

```powershell
$py = (Resolve-Path ".\.venv\Scripts\python.exe").Path
$work = Join-Path $env:TEMP ("F89_" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $work | Out-Null
Copy-Item -LiteralPath ".\测试样件" -Destination "$work\inputs" -Recurse
& $py -B -m zipfile -e ".\打包构建\F89_v0.3_免安装.zip" "$work\Portable F89"
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
$env:PYTHONUTF8 = "1"
$env:PYTHONDONTWRITEBYTECODE = "1"
function Invoke-F89Check([string]$ScriptFile,[int]$TimeoutSec,[string[]]$TestArgs) {
    & $py -B -c "import subprocess,sys; subprocess.run([sys.executable,'-B','-u',sys.argv[1],*sys.argv[3:]],timeout=int(sys.argv[2]),check=True)" ".\验收记录\复验\$ScriptFile" $TimeoutSec $work @TestArgs
    if ($LASTEXITCODE -ne 0) { throw "F89 verification stopped" }
}
Invoke-F89Check "session.py" 210 @("view","1","2","3","5","6b","7","8","9","10")
Invoke-F89Check "verify.py" 120 @("check")
Invoke-F89Check "session.py" 300 @("old","9","10")
Invoke-F89Check "session.py" 510 @("run","9","10","1","2","3","5","6b","7","8","4","6a")
Invoke-F89Check "session.py" 210 @("native","1","2","3","3w","4c","6b")
Invoke-F89Check "session.py" 360 @("frozen","check","1","9","10")
Invoke-F89Check "session.py" 180 @("detail","9","10")
Invoke-F89Check "formats.py" 200 @("check")
Invoke-F89Check "geometry.py" 180 @("check")
```

- [session.py](session.py) 通过无交互入口完成装配重连、转换、截图、保存、编辑和重开。装配截图在 run 阶段生成。批次会保留其他用例的输出，发生异常时检查标准错误和缺失记录。以 `readbacks` 中 11 个 v03、3 个 portable、4 个 native 的 `pass` 为真，以及旧版、额外格式、拆分装配记录完整为准。复跑使用新的临时目录，避免同名另存提示。
- [verify.py](verify.py) 检查最终宏格式、版本、解析命令、终端取消和旧特征行。它在测试会话进程中临时改写与路径探测相关的环境变量，最后恢复。路径占位文件仅用于测试生成的命令。
- [formats.py](formats.py) 从隔离包实际运行格式与终端确认回归。[geometry.py](geometry.py) 复测两版反向偏差、局部缝隙恢复和小角度原语。故障注入仅改变内存中的首次缝合输入。
- [benchmarks.py](benchmarks.py) 可另行运行 `& $py -B ".\验收记录\复验\benchmarks.py" "$work\truth"`。在新的目录生成独立真值 JSON 与二进制 STL，切勿覆盖现有样件。
- [reopen.py](reopen.py) 是本轮留存一致性复核工具。它要求临时目录的 parts 与已留存的 20 份结果逐字节相同。使用本轮文件复查时，按 [reopened.json](../机验数据/reopened.json) 的键名把已留存的 CATPart 复制到另一空白临时工作区下的 parts，再调用 `Invoke-F89Check "reopen.py" 220 @("check")`。新一轮生成的 CATPart 会有不同的时间和文件标识，不宜直接与上一轮二进制哈希比对。

所有交互式菜单操作保留在[人工清单](../人工验收清单.md)中。

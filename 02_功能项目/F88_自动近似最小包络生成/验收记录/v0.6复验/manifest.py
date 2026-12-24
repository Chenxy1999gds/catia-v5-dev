"""Record all current F88 deliveries and the v0.6 audit trail, excluding the manifest itself."""
from pathlib import Path
import os
from zipfile import ZipFile
from portable import ROOT, SRC, REC, DATA, ENGINE, ZIP, sha, baseline

baseline()
runtime = sorted(p for p in (ROOT/"runtime").rglob("*") if p.is_file())
source = sorted(p for p in SRC.iterdir() if p.is_file() and p.suffix.lower() in (".py",".catscript",".txt"))
build = sorted(p for p in ZIP.parent.iterdir() if p.is_file() and p!=ZIP)
assert len(source)==len(build)==4
with ZipFile(ZIP) as z:
    count = len(z.namelist())
    size = sum(x.file_size for x in z.infolist())
    assert count==len(runtime)+2
rows = ["# F88 v0.6 / 2026-12-24 / SHA-256  bytes  path relative to project",
        f"# runtime: {len(runtime)} files, {sum(p.stat().st_size for p in runtime)} bytes",
        f"# ZIP: {count} files, {size} unpacked bytes, {ZIP.stat().st_size} compressed bytes"]
def section(title, paths):
    rows.append(f"\n# {title}")
    for p in paths:
        name = Path(os.path.relpath(p, ROOT)).as_posix()
        rows.append(f"{sha(p)}  {p.stat().st_size}  {name}")
section("EXE and portable ZIP", [ROOT/ENGINE, ZIP])
section("Source (native kernel v0.5, launcher and engine v0.6)", source)
section("Build files", build)
section("Runtime dependencies", [p for p in runtime if p!=ROOT/ENGINE])
section("Read-only baselines", sorted((ROOT/"测试样件").glob("*.CATPart")) +
        [ROOT.parent/"F01_指定坐标系精准包围盒生成/测试样件/F01_IrregularBentTube.CATPart"])
section("Read-only v0.5 archive", sorted((REC/"历史版本归档/v0.5").glob("*")))
section("Instructions and reports", sorted(ROOT.glob("*.md")) + [REC/n for n in ("自动验证.md","方案二自动验证.md","人工验收清单.md")])
section("Reproduction", sorted(p for p in Path(__file__).parent.iterdir() if p.is_file()))
section("Evidence", sorted(DATA.glob("*.json")))
section("Saved and reopened CATPart copies", sorted((REC/"机验产物").glob("F88_v06_*.CATPart")))
section("CATIA snapshots",sorted((REC/"机验截图").glob("v06_*.jpg")))
manifest = REC/"SHA256.txt"
manifest.write_text("\n".join(rows)+"\n",encoding="utf-8")
checked = 0
for line in manifest.read_text("utf-8").splitlines():
    if not line or line.startswith("#"):
        continue
    h, n, rel = line.split("  ", 2)
    path = ROOT/rel
    assert sha(path)==h and path.stat().st_size==int(n), rel
    checked += 1
print("verified", checked, "entries", sha(manifest))

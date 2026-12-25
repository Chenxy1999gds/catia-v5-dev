"""Package only the onedir distribution, two macros and the operator's manual."""
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED

SCRIPT_VERSION = "v0.1"
root = Path(__file__).resolve().parents[1]
runtime = root / "runtime" / "F72_Engine"
files = {name: root / "源码" / name for name in
         ("F72_StartBatchExport.CATScript", "F72_CatiaBridge.CATScript")}
files["README.md"] = root / "README.md"
files.update({p.relative_to(root).as_posix(): p for p in runtime.rglob("*") if p.is_file()})
if not (runtime / "F72_Engine.exe").is_file() or not (runtime / "_internal").is_dir():
    raise FileNotFoundError(runtime)
if any(name.lower().endswith(".chm") for name in files):
    raise ValueError("Unexpected help archive")
archive = Path(__file__).with_name(f"F72_{SCRIPT_VERSION}_免安装.zip")
with NamedTemporaryFile(dir=archive.parent, suffix=".tmp", delete=False) as tmp:
    stage = Path(tmp.name)
try:
    with ZipFile(stage, "w", ZIP_DEFLATED, compresslevel=6) as bundle:
        for name, path in sorted(files.items()):
            bundle.write(path, name)
    with ZipFile(stage) as bundle:
        if sorted(bundle.namelist()) != sorted(files):
            raise ValueError("Unexpected member list")
        for name, path in files.items():
            if sha256(bundle.read(name)).digest() != sha256(path.read_bytes()).digest():
                raise ValueError(name)
    stage.replace(archive)
finally:
    stage.unlink(missing_ok=True)
print(archive, len(files), archive.stat().st_size, sha256(archive.read_bytes()).hexdigest())

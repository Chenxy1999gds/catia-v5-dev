"""Copy only the onedir tree and three macro files. Validate each ZIP member."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
runtime = root / "runtime" / "F89_Engine"
sources = {p.name: p for p in (root / "源码").glob("*.CATScript")}
assert len(sources) == 3 and (runtime / "F89_Engine.exe").is_file()
sources.update({p.relative_to(root).as_posix(): p for p in runtime.rglob("*") if p.is_file()})
archive = Path(__file__).with_name("F89_v0.3_免安装.zip")
stage = archive.with_suffix(".zip.tmp")
with ZipFile(stage, "w", ZIP_DEFLATED, compresslevel=6) as bundle:
    for name, path in sorted(sources.items()):
        bundle.write(path, name)
with ZipFile(stage) as bundle:
    assert set(bundle.namelist()) == set(sources)
    for name, path in sources.items():
        if sha256(bundle.read(name)).digest() != sha256(path.read_bytes()).digest():
            raise ValueError(name)
stage.replace(archive)
print(archive, archive.stat().st_size, sha256(archive.read_bytes()).hexdigest())


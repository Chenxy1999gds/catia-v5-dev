"""Verify the complete onedir tree and exactly two external macros before replacing the ZIP."""
from hashlib import file_digest
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
runtime = root / "runtime" / "F62_Engine"
kernel = "F62_CatiaBridge.CATScript"
expected = {kernel, "F62_StartPython.CATScript"}


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest().upper()


def members():
    files = {p.name: p for p in (root / "源码").glob("*.CATScript")}
    if set(files) != expected:
        raise ValueError(f"Expected {expected}, found {set(files)}")
    files["README.md"] = root / "README.md"
    for p in [root/"源码",root/"runtime",*files.values()]:
        if p.is_symlink() or p.is_junction():
            raise ValueError(f"Unsafe path {p}")
    for name in expected:
        if b'Const SCRIPT_VERSION = "v0.1"' not in files[name].read_bytes():
            raise ValueError("Wrong script version")
    if not (runtime / "F62_Engine.exe").is_file() or not (runtime / "_internal").is_dir():
        raise FileNotFoundError("Run build_runtime.ps1 first")
    for path in (runtime, *runtime.rglob("*")):
        if path.is_symlink() or path.is_junction() or path.suffix.lower() == ".py" or path.name.lower() == ".venv":
            raise ValueError(f"Unexpected runtime entry: {path}")
        if path.is_file():
            files[path.relative_to(root).as_posix()] = path
    return files


def main():
    sources = members()
    archive = Path(__file__).with_name("F62_v0.1_免安装.zip")
    stage = archive.with_suffix(".zip.tmp")
    try:
        with ZipFile(stage, "w", ZIP_DEFLATED, compresslevel=6) as bundle:
            for name, path in sorted(sources.items()):
                bundle.write(path, name)
        with ZipFile(stage) as bundle:
            if sorted(bundle.namelist()) != sorted(sources) or sources != members():
                raise ValueError("ZIP file list mismatch, duplicate entry or changed runtime")
            for name, path in sources.items():
                with bundle.open(name) as stream:
                    if file_digest(stream, "sha256").hexdigest().upper() != digest(path):
                        raise ValueError(f"SHA-256 mismatch: {name}")
        stage.replace(archive)
    finally:
        stage.unlink(missing_ok=True)
    print(f"{archive}  files={len(sources)}  bytes={archive.stat().st_size}  SHA-256={digest(archive)}")


if __name__ == "__main__":
    main()

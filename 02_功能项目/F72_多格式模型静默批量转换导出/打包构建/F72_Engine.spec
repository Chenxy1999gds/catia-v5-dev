# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata
SCRIPT_VERSION = "v0.1"
source = Path(SPECPATH).parent / "源码"
exclude = ["pycatia", "tkinter", "_tkinter", "matplotlib", "numpy", "scipy", "pandas",
           "PyQt5", "PyQt6", "PySide2", "PySide6", "pythonwin", "win32ui", "IPython",
           "pytest", "notebook"]
a = Analysis([str(source / "F72_BatchExport.py")], pathex=[str(source)],
             datas=copy_metadata("pywin32"), hiddenimports=["pythoncom", "win32timezone"],
             excludes=exclude, noarchive=False)
a.datas = [x for x in a.datas if not x[0].lower().endswith(".chm")]
a.binaries = [x for x in a.binaries if not x[0].lower().endswith(".chm")]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="F72_Engine",
          console=True, upx=False, strip=False)
coll = COLLECT(exe, a.binaries, a.datas, name="F72_Engine", upx=False, strip=False)

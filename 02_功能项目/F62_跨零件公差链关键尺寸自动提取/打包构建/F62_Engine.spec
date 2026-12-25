# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, copy_metadata
source = Path(SPECPATH).parent / "源码"
datas = []
for pkg in ("numpy","scipy","openpyxl","pywin32"):
    datas.extend(copy_metadata(pkg))
exclude = "pycatia tkinter _tkinter matplotlib vtk vtkmodules PyQt5 PyQt6 PySide2 PySide6 IPython pytest notebook pythonwin win32ui".split()
hidden = ["win32timezone","win32com.client","pythoncom","scipy.stats","openpyxl.chart"]
hidden += collect_submodules("scipy._external.array_api_compat.numpy")
a = Analysis([str(source/"F62_ToleranceStackup.py")], pathex=[str(source)], binaries=[], datas=datas,
             hiddenimports=hidden, excludes=exclude, noarchive=False)
a.datas = [x for x in a.datas if not x[0].lower().endswith(".chm")]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="F62_Engine", console=True, upx=False, strip=False)
coll = COLLECT(exe, a.binaries, a.datas, name="F62_Engine", upx=False, strip=False)

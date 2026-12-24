# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, copy_metadata

source = Path(SPECPATH).parent / "源码"
datas = []
for name in ("numpy", "scipy", "pywin32"):
    datas.extend(copy_metadata(name))
# scipy 1.13.1 dispatches array API functions through this namespace.
hidden = ["pythoncom", "win32timezone", "scipy.spatial._qhull"]
hidden += collect_submodules("scipy._lib.array_api_compat.numpy")
exclude = ["trimesh", "pycatia", "tkinter", "_tkinter", "matplotlib", "vtk", "vtkmodules",
           "pythonwin", "win32ui", "PyQt5", "PyQt6", "PySide2", "PySide6", "IPython",
           "pytest", "notebook", "scipy.optimize",
           # Do not freeze a workstation COM cache. Let pywin32 use its TEMP fallback.
           "win32com.gen_py"]
a = Analysis([str(source / "F88_AutoBoundingBox.py")], pathex=[str(source)],
             binaries=[], datas=datas, hiddenimports=hidden, excludes=exclude, noarchive=False)
a.datas = [item for item in a.datas if not item[0].lower().endswith(".chm")]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="F88_Engine",
          console=True, upx=False, strip=False, disable_windowed_traceback=False)
coll = COLLECT(exe, a.binaries, a.datas, name="F88_Engine", upx=False, strip=False)

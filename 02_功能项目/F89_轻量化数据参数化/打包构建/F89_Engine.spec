# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, copy_metadata, collect_delvewheel_libs_directory
root = Path(SPECPATH).parent
source = root / '源码'
datas, binaries = collect_delvewheel_libs_directory('OCP', libdir_name='cadquery_ocp_novtk.libs')
for item in ('numpy','scipy','trimesh','cadquery-ocp-novtk','pywin32'):
    datas.extend(copy_metadata(item))
exclude = ['pycatia', 'tkinter', '_tkinter', 'matplotlib', 'vtk', 'vtkmodules', 'pythonwin',
           'win32ui', 'PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'IPython', 'pytest', 'notebook']
a = Analysis([str(source / 'F89_LightweightToBRep.py')], pathex=[str(source)],
             binaries=binaries, datas=datas, hiddenimports=['OCP.OCP','pythoncom','win32timezone'] + collect_submodules('scipy._external.array_api_compat.numpy'),
             excludes=exclude, noarchive=False)
a.datas = [x for x in a.datas if not x[0].lower().endswith('.chm')]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='F89_Engine',
          console=True, upx=False, strip=False, disable_windowed_traceback=False)
coll = COLLECT(exe, a.binaries, a.datas, name='F89_Engine', upx=False, strip=False)


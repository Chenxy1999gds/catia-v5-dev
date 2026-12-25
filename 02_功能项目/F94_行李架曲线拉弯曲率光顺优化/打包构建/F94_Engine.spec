# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
root = Path(SPECPATH).parent
source = root / '源码'
# Both profiles are compiled into the same entry module. Only the macros live next to runtime/.
entry = source/'F94_FairingEngine.py'
if not all(name in entry.read_text(encoding='utf-8') for name in ('_solve_default', '_solve_min_deviation')):
    raise ValueError('F94 v0.5 requires both solver profiles')
a = Analysis([str(entry)], pathex=[str(source)],
             hiddenimports=['pythoncom', 'win32timezone', 'win32com.client'],
             excludes=['matplotlib','scipy','IPython','pytest','notebook','PyQt5','PyQt6',
                       'PySide2','PySide6','pythonwin','win32ui'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='F94_Engine', console=True,
          upx=False, strip=False)
coll = COLLECT(exe, a.binaries, a.datas, name='F94_Engine', upx=False, strip=False)

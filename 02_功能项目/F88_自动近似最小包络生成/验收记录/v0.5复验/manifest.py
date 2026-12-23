"""Recheck original samples and links, then rebuild this iteration's file list."""
from pathlib import Path
import hashlib,re,json
root=Path.cwd()
r=Path("验收记录")
st=json.loads((r/'静态复核.json').read_text('utf8'))
docs=[Path(n) for n in ('README.md','方案二使用说明.md','立项方案.md')]+[r/n for n in ('自动验证.md','方案二自动验证.md','人工验收清单.md')]
allfiles=docs+[Path("源码")/k for k in st["v0.5"]]+[r/a for a in ("机验明细.json","静态复核.json","命令行实测.json","空闲会话复测.json","数值复核.json")]
for s in ("机验截图","机验产物","v0.5复验","历史版本归档/v0.4"):
    allfiles+=sorted(f for f in (r/s).rglob('*') if f.is_file() and '__pycache__' not in f.parts)
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest().upper()
for k,h in st["samples"].items():
    p=next(root.parent.glob("F01_*/测试样件/"+k)) if k.startswith("F01") else root/'测试样件'/k
    assert digest(p)==h
for k,h in st["v0.4"].items():
    p=r/'历史版本归档/v0.4'/k
    assert digest(p)==h and p.stat().st_file_attributes&1
for k,h in st["v0.5"].items():assert digest(Path("源码")/k)==h
target=r/"v0.5文件清单.sha256"
target.write_text("".join(f"{digest(f)}  {f.as_posix()}\n" for f in allfiles),encoding="utf8")
bad=[]
count=0
for p in docs+[r/'v0.5复验/README.md']:
    for uri in re.findall(r'\]\(([^)]+)\)',p.read_text('utf8')):
        if uri.startswith('http'):continue
        count+=1
        if not (p.parent/uri.split('#')[0]).exists():bad.append([p.name,uri])
print(len(allfiles),'files',count,'links',bad,'manifest',digest(target))
print('manual items',sum('待验' in x for x in (r/'人工验收清单.md').read_text('utf8').splitlines()))
assert not bad

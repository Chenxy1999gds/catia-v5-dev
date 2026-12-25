"""No live CATIA connection is needed for these checks."""
import json,os,subprocess,sys,tempfile,re,stat,hashlib,shutil,_winapi
from pathlib import Path
SCRIPT_VERSION = "v0.1"
pr=Path.cwd()
src=pr/"源码"
sys.path.insert(0,str(src))
import F72_BatchExport as f
w=Path(os.environ['TEST_F72_ROOT'])
base=Path(tempfile.mkdtemp(prefix="offline",dir=w))
samples=pr/'测试样件'
exe=pr/'runtime/F72_Engine/F72_Engine.exe'
results={}
for p in src.glob("*.CATScript"):
    buf=p.read_bytes()
    text=buf.decode("ascii")
    assert text.splitlines()[0]=='Language="VBSCRIPT"' and 'Const SCRIPT_VERSION = "v0.1"' in text
    assert text.endswith('\r\n') and not re.search(r"(?<!\r)\n|\r(?!\n)",text)
    assert not re.search(r'\bAs\s+Selection',text,re.I)
    if "Bridge" in p.name:assert not re.search(r'MsgBox|SelectElement|InputBox',text,re.I)
    results[p.name]=dict(sha256=hashlib.sha256(buf).hexdigest(),lines=len(text.splitlines()),ascii=True,crlf=True,bom=False)
assert len(results)==2
assert f.formats("step,iges,vrml,3d,2d")==["stp","igs","wrl","stl","3dxml","pdf","dwg","dxf"]
for bad,good in [(' F72/SFT|002* ','_F72_SFT_002__'),('a. ','a__'),('a:\x00b','a__b'),('CON','_CON'),('com9.txt','_com9.txt'),('LPT1','_LPT1')]:
    assert f.sanitize(bad)==good
try:f.check_path(base/('a'*260))
except ValueError:pass
else:raise AssertionError('path not rejected')
results['naming']='aliases, reserved names, control characters, edge spaces, MAX_PATH passed'
folder=base/'scan'
shutil.copytree(samples,folder)
external=base/'outside'
external.mkdir()
shutil.copyfile(samples/'F72_Bracket.CATPart',external/'outside.CATPart')
_winapi.CreateJunction(str(folder),str(folder/'loop'))
_winapi.CreateJunction(str(external),str(folder/'external'))
assert (folder/'loop').is_junction() and (folder/'external').is_junction()
results['junctions']=['loop','outside']
try:
    os.symlink(external,folder/'symlink',target_is_directory=True)
    os.symlink(external/'outside.CATPart',folder/'link.CATPart')
    results['symlink']='file and directory'
except OSError as e:
    # No symlink privilege is required to pass a real, existing NTFS link to scan().
    from unittest.mock import patch
    from contextlib import nullcontext
    with os.scandir(Path(os.environ['SystemDrive']+'/Users')) as entries:
        link=next(item for item in entries if item.is_symlink())
    with patch.object(os,'scandir',side_effect=[nullcontext([link])]) as listing:
        assert f.scan(folder,True)==[] and listing.call_count==1
    results['symlink']=dict(create_error=e.winerror,entry=link.path,tag=link.stat(follow_symlinks=False).st_reparse_tag,
                            followed=False,method='existing NTFS DirEntry supplied to scan via one-item iterator')
assert len(f.scan(folder,True))==8 and len(f.scan(folder,False))==5
def test(name,args,stdin='',code=0,source=folder):
    dest=base/name
    cmd=[exe,'--source',source,'--output',dest,'--bridge-dir',base/'no_bridge',*args]
    result=subprocess.run(cmd,input=stdin,encoding='utf-8',capture_output=True,timeout=25)
    assert result.returncode==code and not dest.exists(),(name,result)
    results[name]=dict(code=code,no_output=True,stdout=result.stdout,stderr=result.stderr)
flags=['--formats','all','--recursive','--layout','flat','--conflict','suffix','--step-ap','keep']
test('dry',['--dry-run','--formats','all'])
assert "CATPart 5" in results['dry']['stdout'] and "CATProduct 1" in results['dry']['stdout'] and 'CATDrawing 2' in results['dry']['stdout']
for name,stdin in [('enter','\n'),('no','n\n'),('eof',''),('invalid','abc\n')]:
    test(name,flags,stdin)
    assert '已取消' in results[name]['stdout'] and '确认导出' in results[name]['stdout']
test('bad_format',['--formats','stp,invalid','--yes'],code=2)
test('bad_date',['--date','20260230','--dry-run'],code=2)
test('dry_top',['--no-recursive','--dry-run'])
assert 'CATPart 3' in results['dry_top']['stdout']
test('bad_source',['--yes'],source=base/'none',code=2)
(base/'empty').mkdir()
test('empty_preview',['--dry-run'],source=base/'empty')
print(results['symlink'],list(results))
(w/'offline.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')

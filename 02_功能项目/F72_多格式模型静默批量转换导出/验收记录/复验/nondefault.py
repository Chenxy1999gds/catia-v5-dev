"""Prove that restoration also works with non-default initial values."""
from common import *
SCRIPT_VERSION = "v0.1"
assert app.Documents.Count==0
raw=invoke("SnapshotSettings")
try:
    app.DisplayFileAlerts=False
    ctrl=app.SettingControllers.Item("CATSdeStepSettingCtrl")
    ctrl.AttAP=4
    before=invoke('SnapshotSettings')
    assert before.startswith('0|4|')
    base=Path(tempfile.mkdtemp(prefix='nondefault',dir=w))
    d=base/'in'
    d.mkdir()
    shutil.copyfile(samples/'F72_Bracket.CATPart',d/'F72_Bracket.CATPart')
    subprocess.run([pr/'runtime/F72_Engine/F72_Engine.exe','--session-key',key,'--source',d,'--output',base/'out',
                    '--formats','stp','--step-ap','203','--date','20261225','--yes'],timeout=180,check=True)
    after=invoke('SnapshotSettings')
    result=json.loads((base/'out/F72_Export_Summary.json').read_text(encoding='utf8'))
    assert before==after and result['restored'] and 'CONFIG_CONTROL_DESIGN' in result['details'][0]['SettingNote']
    print("PASS",after)
    save(w/'nondefault.json',result)
finally:
    assert invoke("RestoreSettings",raw).startswith('OK|')
    assert invoke('SnapshotSettings')==raw
    assert app.Documents.Count==0

"""Re-open scratch copies of the retained CATParts, including both archive controls."""
import json
import hashlib
import shutil
from session import a, t, rec, read, close, save, np

folder = t / "reopen"
folder.mkdir(exist_ok=True)
all_results = {}
for saved in sorted((t / "parts").glob("*.CATPart")):
    source = rec / "机验产物" / saved.name
    path = folder / source.name
    shutil.copy2(source, path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == hashlib.sha256(saved.read_bytes()).hexdigest()
    doc = a.Documents.Open(str(path))
    try:
        values = read(doc, False)
        tag, case = source.stem.split("_")[1:3]
        record = json.loads((rec / "机验数据" / f"{tag}_{case}.json").read_text(encoding="utf8"))
        assert np.allclose(values["measure"], record["spa"]["measure"], rtol=1.e-7)
        assert values["parameters"]["ScriptVersion"] == ("v0.2" if tag in ("native","v02") else "v0.3")
        assert int(values["parameters"]["OutputFaces"]) == record["OutputFaces"]
        all_results[path.name] = dict(measure=values["measure"],sha256=digest,version=values["parameters"]["ScriptVersion"])
        print("verified",path.name,values["measure"],flush=True)
    finally:
        close(doc)
assert len(all_results)==20
save("reopened",all_results)
print("end",a.Windows.Count,a.Documents.Count)


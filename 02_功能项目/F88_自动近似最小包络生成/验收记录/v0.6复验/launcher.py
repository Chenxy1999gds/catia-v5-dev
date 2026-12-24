"""Exercise actual unmodified portable CATScript entry points without any dialogs."""
from pathlib import Path
import json
import sys
import time
import tempfile
import shutil
import subprocess
import psutil
from portable import DATA, ROOT, SRC, LAUNCHER, SCRIPT, ENGINE, KERNEL, sha, save
from matrix06 import a, HOME, check_session, call, limit, case, choose, status, inspect

QA = Path(__file__).parent
data = {}


def env(key, value=None):
    return call(QA/"SessionEnv.CATScript", "SessionValue", key, "get" if value is None else "set",
                "" if value is None else str(value))


def resolve(key, override, exe, folder=None):
    actual = call(HOME/LAUNCHER, "ResolveLaunchCommand", str(override), False)
    print(key, actual, flush=True)
    data[key] = actual
    if folder is None:
        assert actual.startswith("ERROR|") and exe in actual, actual
        return
    base = f'OK|exe|"{exe}"'
    if exe.name=="python.exe":
        base = f'OK|python|"{exe}" -B -X utf8 "{folder/SCRIPT}"'
    assert actual == base + f' --from-catia --bridge-dir "{folder}"', actual


def fingerprint(folder):
    if not folder.exists():
        return None
    return {p.relative_to(folder).as_posix():sha(p) if p.is_file() else None for p in folder.rglob("*")}


def copy(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    return dest


def discovery(tmp):
    # Isolate only this QA process's LOCALAPPDATA. Never rename or edit the user's folder.
    keys = ["F88_HOME","F88_PROJECT_DIR","F88_ENGINE_EXE","F88_BRIDGE_DIR","LOCALAPPDATA","PATH"]
    original = {key:env(key) for key in keys}
    assert not any(original[k] for k in keys[:4])
    config = Path(original["LOCALAPPDATA"])/"CATIA_F88"
    before = fingerprint(config)
    if before is not None:
        shutil.copytree(config, tmp/"backup")
        assert fingerprint(tmp/"backup")==before
    local = tmp/"隔离 Local"
    memory = local/"CATIA_F88/runtime_path.txt"
    memory.parent.mkdir(parents=True)
    try:
        assert env("LOCALAPPDATA",local) == str(local)
        memory.write_text(str(ROOT/ENGINE)+"\n", encoding="utf-16")
        resolve("01_new_before_memory", HOME, HOME/ENGINE, HOME)
        assert env("F88_HOME",HOME)==str(HOME)
        resolve("home", "", HOME/ENGINE, HOME)
        assert env("F88_ENGINE_EXE",ROOT/ENGINE)==str(ROOT/ENGINE)
        resolve("engine_override", "", ROOT/ENGINE, HOME)
        env("F88_ENGINE_EXE","")
        env("F88_HOME","")
        env("F88_PROJECT_DIR",HOME)
        resolve("project_env", "", HOME/ENGINE, HOME)
        env("F88_PROJECT_DIR","")
        d = tmp/"dev"/"project"/"源码"
        p, g = d.parent, d.parent.parent
        copy(SRC/KERNEL, d/KERNEL)
        copy(SRC/SCRIPT, d/SCRIPT)
        python = Path(sys.executable)
        venv = copy(python, p/".venv/Scripts/python.exe")
        assert env("LOCALAPPDATA") == str(local)
        resolve("02_memory", p, ROOT/ENGINE, d)
        memory.write_text(str(ROOT/ENGINE),encoding="utf-8")
        resolve("02_utf8", p, ROOT/ENGINE, d)
        memory.write_text(str(tmp/"absent.exe"),encoding="utf-16")
        resolve("05_venv", p, venv, d)
        shared_py = copy(python, p/"_runtime/python/python.exe")
        resolve("04_shared_py", d, shared_py, d)
        shared = copy(HOME/ENGINE, g/"_runtime/F88_Engine/F88_Engine.exe")
        resolve("04_shared_exe", d, shared, d)
        private = copy(python, d/"runtime/python/python.exe")
        resolve("03_private", d, private, d)
        for file in (venv, shared, shared_py, private):
            file.unlink()
        stub = copy(python, tmp/"WindowsApps/python.exe")
        env("PATH", str(stub.parent)+";"+str(python.parent))
        resolve("05_path", d, python, d)
        env("PATH", str(stub.parent))
        resolve("05_no_alias", d, "No compatible")
        env("PATH",original["PATH"])
        noexe = tmp/"noengine"/"isolated"
        copy(SRC/KERNEL, noexe/KERNEL)
        resolve("missing_engine", noexe, "No compatible")
        resolve("missing_kernel", tmp/"absent", KERNEL)
        assert "missing" in call(HOME/LAUNCHER,"LaunchF88",str(tmp/"absent"))
        for name, path, folder in [
                ("root_exe", noexe/"F88_Engine.exe", noexe),
                ("subdir_exe", noexe/"F88_Engine/F88_Engine.exe", noexe),
                ("parent_runtime", p/ENGINE, d)]:
            copy(HOME/ENGINE, path)
            resolve(name,folder,path,folder)
            path.unlink()
        env("F88_ENGINE_EXE", HOME/ENGINE)
        data["reverse_or_library"] = call(HOME/LAUNCHER,"ResolveLaunchCommand","",False)
        assert data["reverse_or_library"].startswith("OK|exe|")
    finally:
        for k in reversed(keys):
            if env(k)!=original[k]:
                assert env(k,original[k])==original[k]
        assert fingerprint(config)==before
        data.update(config_existed=before is not None, config_unchanged=True, process_env_restored=True)
    save("discovery.json", data)


def asynchronous(timed=False):
    with case(0) as d:
        items = [d.Part.MainBody]
        choose(d, items)
        before = status(d)
        processes = set(psutil.pids())
        start = time.perf_counter()
        if timed:
            result = call(QA/"TimedLaunch.CATScript", "TimedLaunch", str(HOME))
        else:
            result = call(HOME/LAUNCHER, "LaunchF88", str(HOME))
        elapsed = time.perf_counter()-start
        internal = None
        if timed:
            seconds, result = result.split("|",1)
            internal = float(seconds)
        print("LaunchF88", repr(result), elapsed, "native",internal,flush=True)
        assert result=="", result
        for _ in range(100):
            engines = [p for p in psutil.process_iter(["pid","name"])
                       if p.pid not in processes and p.info["name"]=="F88_Engine.exe"
                       and Path(p.exe()) == HOME/ENGINE]
            if engines:
                break
            time.sleep(.05)
        assert len(engines)==1
        engine = engines[0]
        cmd = engine.cmdline()
        assert cmd[1:]==["--from-catia","--bridge-dir",str(HOME)]
        cp = subprocess.run([sys.executable,"-B","-X","utf8",str(QA/"feed_console.py"),str(engine.pid),str(HOME/ENGINE)],
                            input="y\n\n", text=True, capture_output=True, encoding="utf-8", timeout=70,
                            creationflags=subprocess.CREATE_NO_WINDOW)
        print(cp.returncode,cp.stdout,cp.stderr,flush=True)
        assert cp.returncode==0
        engine.wait(timeout=15)
        after = status(d)
        assert after[5:]==[x+1 for x in before[5:]] and before[:5]==after[:5]
        row = inspect(d, d.Part.HybridBodies.Item(after[5]).Name, items)
        assert abs(row["mm3"]-252000) < .001 and "252000" in cp.stdout
        save("async.json",dict(return_s=elapsed, native_s=internal, pid=engine.pid, cmd=cmd, console=cp.stdout,
                               before=before, after=after, box=row))
        return elapsed


if __name__=="__main__":
    with limit(180):
        state = check_session()
        data["probe"] = call(HOME/LAUNCHER, "Probe", "")
        assert data["probe"] == "v0.6"
        if "async" not in sys.argv:
            with tempfile.TemporaryDirectory(prefix="F88_Launch_") as folder:
                discovery(Path(folder))
        if "discovery" not in sys.argv:
            trials = []
            for idx in range(5):
                asynchronous()
                trials.append(json.loads((DATA/"async.json").read_text("utf-8")))
                save("async_trials.json",trials)
            assert max(t["return_s"] for t in trials) < .2
        assert state == check_session()

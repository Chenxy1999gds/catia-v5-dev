"""F72 — CATIA V5 batch export. Run --help for the CLI."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import queue
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from urllib.parse import unquote

SCRIPT_VERSION = "v0.1"
FROZEN = bool(getattr(sys, "frozen", False))
BRIDGE = "F72_CatiaBridge.CATScript"
DIRS = dict(stp="STEP", igs="IGES", stl="STL", **{"3dxml": "3DXML"},
            wrl="VRML", pdf="PDF", dwg="DWG", dxf="DXF")
ALL = tuple(DIRS)
PRESETS = {"all": ALL, "3d": ALL[:5], "2d": ALL[5:]}
ALIASES = {"step": "stp", "iges": "igs", "vrml": "wrl"}
TYPES = {"CATPart": ALL[:5], "CATProduct": ALL[:5], "CATDrawing": ALL[5:]}
EXTS = {"." + name.lower(): name for name in TYPES}
UNSUPPORTED = "UNSUPPORTED_CATPRODUCT_STL: CATIA V5 ProductDocument 不支持原生 ExportData 直接输出 STL"
COLUMNS = ("Index,RelativePath,SourceDocType,PartNumber,Revision,TargetFormat,Status,"
           "OutputFile,SizeBytes,ElapsedSec,SettingNote,Note").split(",")
CSV_NAME = "F72_Export_Manifest.csv"
SUMMARY_NAME = "F72_Export_Summary.json"
DEFAULT_FORMATS = "stp,igs,stl,pdf"


def bridge_path(override):
    base = Path(sys.executable if FROZEN else __file__).resolve().parent
    roots = [Path(override).resolve()] if override else [base, base.parent, base.parent.parent]
    candidates = [d / BRIDGE for root in roots for d in (root, root / "源码")]
    return next((p for p in candidates if p.is_file()), candidates[0])


def self_check(bridge):
    import pythoncom
    import win32com.client
    exists = bridge.is_file()
    print(json.dumps(dict(version=SCRIPT_VERSION, frozen=FROZEN, python=platform.python_version(),
                          libraries={"pywin32": importlib.metadata.version("pywin32")},
                          bridge_exists=exists, bridge_path=str(bridge), executable=sys.executable,
                          bridge_sha256=hashlib.sha256(bridge.read_bytes()).hexdigest() if exists else None)))
    return 0 if exists else 2


def worker():
    """COM lives in one STA. The outer process can time out a hung server call."""
    import win32com.client
    app = None
    for line in sys.stdin:
        try:
            folder, function, args, session_key = json.loads(line)
            if app is None:
                try:
                    if session_key:
                        # Isolated verification host. Never fall back to a different running user session.
                        import pythoncom
                        key = str(Path(session_key).resolve(strict=True))
                        obj = pythoncom.GetRunningObjectTable().GetObject(pythoncom.CreateFileMoniker(key))
                        box = win32com.client.Dispatch(obj.QueryInterface(pythoncom.IID_IDispatch))
                        candidate = box.Item("App")
                        if candidate.SystemService.Environ("F72_TEST_KEY") != key:
                            raise RuntimeError("测试实例标识不一致")
                        app = candidate
                    else:
                        app = win32com.client.GetActiveObject("CATIA.Application")
                except Exception as exc:
                    raise RuntimeError("无法连接 CATIA，请先启动 CATIA V5，并确保两者使用相同用户和权限。") from exc
            value = app.SystemService.ExecuteScript(folder, 1, BRIDGE, function, tuple(args))
            if not isinstance(value, str) or not value or value.startswith("ERROR|"):
                raise RuntimeError(f"{function}: {value}")
            result = [True, value]
        except Exception as exc:
            result = [False, str(exc)]
        print(json.dumps(result), flush=True)


class Session:
    def __init__(self, bridge, session_key):
        self.session_key = session_key
        self.folder = str(bridge.parent)
        self.proc = None

    def start(self):
        cmd = [sys.executable] if FROZEN else [sys.executable, "-B", str(Path(__file__).resolve())]
        proc = self.proc = subprocess.Popen(cmd + ["--com-worker"], text=True, encoding="ascii",
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          creationflags=subprocess.CREATE_NO_WINDOW)
        replies = self.replies = queue.Queue()

        def read():
            try:
                for line in proc.stdout:
                    replies.put(line)
            finally:
                replies.put(None)
        threading.Thread(target=read, daemon=True).start()

    def call(self, function, *args):
        if self.proc is None:
            self.start()
        try:
            self.proc.stdin.write(json.dumps([self.folder, function, args, self.session_key]) + "\n")
            self.proc.stdin.flush()
            line = self.replies.get(timeout=120 if function == "ExportOpenDoc" else 60)
            if not line:
                raise BrokenPipeError("COM 代理进程已退出")
            success, value = json.loads(line)
        except (queue.Empty, OSError, ValueError) as exc:
            self.stop()
            raise RuntimeError(f"{function} 通信中断或超时，请检查 CATIA 会话。") from exc
        if not success:
            raise RuntimeError(value)
        return value

    def stop(self):
        if self.proc is not None:
            proc, self.proc = self.proc, None
            try:
                proc.stdin.close()
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()  # Only our COM client, never CNEXT.
                proc.wait(timeout=5)


def scan(source, recursive):
    found = []
    pending = [source]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                if entry.is_symlink() or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    continue
                path = Path(entry.path)
                if recursive and entry.is_dir(follow_symlinks=False):
                    pending.append(path)
                elif entry.is_file(follow_symlinks=False) and path.suffix.lower() in EXTS:
                    found.append(path.relative_to(source))
    return sorted(found, key=lambda p: (p.as_posix().casefold(), p.as_posix()))


def formats(text):
    result = {}
    for name in text.lower().replace("，", ",").split(","):
        name = name.strip()
        for ext in PRESETS.get(name, (ALIASES.get(name, name),)):
            if ext not in DIRS:
                raise ValueError(f"非法格式 {name!r}，支持 {','.join(ALL)} 或 all,3d,2d")
            result[ext] = None
    return list(result)


def sanitize(text):
    value = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "_", text)
    value = re.sub(r"^ +|[ .]+$", lambda m: "_" * len(m[0]), value)
    if re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", value, re.I):
        value = "_" + value
    return value or "_"


def check_path(path):
    if len(str(path).encode("utf-16-le")) >= 520 or len(path.name.encode("utf-16-le")) > 510:
        raise ValueError("路径超过 Windows MAX_PATH 限制，请缩短输出路径或图号")


def schema(path, ap):
    with path.open("rb") as fp:
        header = fp.read(65536).decode("ascii", "ignore")
    match = re.search(r"FILE_SCHEMA\s*\((.*?)\)\s*;", header, re.S | re.I)
    if not match:
        raise ValueError("缺少 STEP FILE_SCHEMA")
    value = match[1].strip()
    if ap != "keep" and {"203": "CONFIG_CONTROL_DESIGN", "214": "AUTOMOTIVE_DESIGN",
                         "242": "AP242"}[ap] not in value.upper():
        raise ValueError(f"STEP 协议不匹配 AP{ap} / {value}")
    return value


def commit_files(pairs, overwrite, stage):
    # File-level atomic replace. Keep previous versions for a multi-sheet rollback.
    changed = []
    try:
        for src, dst in pairs:
            check_path(dst)
            backup = None
            if overwrite and os.path.lexists(dst):
                if dst.is_symlink() or not dst.is_file():
                    raise ValueError(f"拒绝覆盖链接或目录 {dst}")
                backup = stage / f".previous-{len(changed)}"
                shutil.copy2(dst, backup)
            (src.replace if overwrite else src.rename)(dst)
            changed.append((dst, backup))
    except Exception:
        for dst, backup in reversed(changed):
            if backup is not None:
                backup.replace(dst)
            else:
                dst.unlink()
        raise


def export(session, args, path, rel, pn, rev, ext, row):
    folder = args.output
    if args.layout == "by-format":
        folder /= DIRS[ext]
    elif args.layout == "mirror":
        folder /= rel.parent
    if not folder.resolve().is_relative_to(args.output):
        raise ValueError("输出子目录越界")
    stem = "-".join([sanitize(pn)] + ([sanitize(rev or args.empty_rev_token)]
                                     if rev or args.empty_rev_token else []) + [args.date])
    check_path(folder / f"{stem}.{ext}")
    folder.mkdir(parents=True, exist_ok=True)
    ap = args.step_ap if ext == "stp" else "keep"
    pdf = args.pdf_multisheet if ext == "pdf" else "keep"
    with tempfile.TemporaryDirectory(prefix=".f72-", dir=folder) as tmp:
        stage = Path(tmp)
        target = stage / f"{stem}.{ext}"
        check_path(target)
        if args.conflict == "skip" and (folder / target.name).exists():
            row.update(Status="SKIP", Note="CONFLICT: 已存在 " + target.name)
            return
        setting = session.call("ExportOpenDoc", str(path), str(target), ext, ap, pdf)
        row["SettingNote"] = setting[3:].strip() or "keep"
        outputs = sorted([p for p in stage.iterdir() if p.is_file() and p.suffix.lower() == "." + ext],
                         key=lambda p: p.name.casefold())
        if not outputs or any(p.stat().st_size == 0 for p in outputs):
            raise ValueError("ExportData 未生成有效文件，请核对格式许可、源文件与目标路径")
        if ext == "stp":
            row["SettingNote"] += " FILE_SCHEMA=" + schema(outputs[0], ap)
        if ext == "pdf":
            row["SettingNote"] += f" files={len(outputs)}"
        tails = []
        for i, p in enumerate(outputs, 1):
            tail = p.stem[len(stem):] if p.stem.casefold().startswith(stem.casefold()) else ""
            if not tail and len(outputs) > 1 and p != target:
                tail = f"_{i}"
            tails.append(tail + "." + ext)
        if len(set(t.casefold() for t in tails)) != len(tails):
            raise ValueError("分页文件名重复")
        count = 1
        while True:
            base = stem if count == 1 else f"{stem}_{count}"
            dests = [folder / (base + tail) for tail in tails]
            if args.conflict == "overwrite" or not any(os.path.lexists(p) for p in dests):
                break
            if args.conflict == "skip":
                row.update(Status="SKIP", Note="CONFLICT: 已存在同名分页文件")
                return
            count += 1
        size = sum(p.stat().st_size for p in outputs)
        commit_files(zip(outputs, dests), args.conflict == "overwrite", stage)
        row.update(Status="OK", OutputFile="|".join(p.relative_to(args.output).as_posix() for p in dests),
                   SizeBytes=size, Note=f"CONFLICT: 改名为 {base}" if count > 1 else "")


def session_info(session):
    head, *documents = session.call("GetSessionInfo", "").split("\n")
    release, sp, alerts = head.split("|")
    return dict(release=release, service_pack=sp, display_file_alerts=alerts, documents=documents)


def snapshot(value):
    alerts, ap, *settings = value.split("|")
    return dict(DisplayFileAlerts=bool(int(alerts)), AttAP=ap, controllers=dict(s.split("=", 1) for s in settings))


def convert(session, args, rel, report):
    kind = EXTS[rel.suffix.lower()]
    targets = [f for f in args.formats if f in TYPES[kind]]
    if not targets:
        return
    path = args.source / rel
    pn, rev, owned, error = rel.stem, "", False, ""
    start = time.monotonic()
    if kind != "CATProduct" or targets != ["stl"]:
        try:
            if str(path).casefold() not in report["_protected"] and path.stat().st_size < 64:
                raise ValueError("INVALID_SOURCE: 文件不足 64 字节，无法构成 CATIA 文档")
            result = session.call("OpenAndInspectMeta", str(path))
            _, flag, number, revision, origin = result.split("\t")
            owned = bool(int(flag))
            if str(path).casefold() in report["_protected"]:
                owned = False
            pn = unquote(number) if number.strip() else rel.stem
            rev = unquote(revision) if revision.strip() else ""
            report["opened"].append(dict(source=rel.as_posix(), new=owned, metadata=origin))
        except Exception as exc:
            error = str(exc)
    try:
        for ext in targets:
            row = dict(Index=len(report["details"]) + 1, RelativePath=rel.as_posix(), SourceDocType=kind,
                       PartNumber=pn, Revision=rev, TargetFormat=ext, Status="ERR", OutputFile="",
                       SizeBytes=0, ElapsedSec="", SettingNote="keep", Note="")
            if kind == "CATProduct" and ext == "stl":
                row.update(Status="SKIP", Note=UNSUPPORTED)
            elif error:
                row["Note"] = error
            else:
                try:
                    export(session, args, path, rel, pn, rev, ext, row)
                except Exception as exc:
                    row["Note"] = str(exc)
                    if "AttAP" in str(exc) or "RESTORE" in str(exc):
                        row["SettingNote"] = str(exc)
            row["ElapsedSec"] = f"{time.monotonic() - start:.3f}"
            report["details"].append(row)
            print(row["Status"], rel, ext, row["Note"], flush=True)
            start = time.monotonic()
    finally:
        if owned:
            try:
                session.call("CloseIfOpened", str(path), True)
            except Exception as exc:
                report["errors"].append(f"{rel}: {exc}")


def atomic_write(path, writer, encoding="utf-8"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding=encoding, newline="",
                                     delete=False) as fp:
        tmp = Path(fp.name)
        writer(fp)
    tmp.replace(path)


def save_report(args, report):
    report.pop("_protected", None)
    counts = Counter(r["Status"] for r in report["details"])
    report["counts"] = {key: counts[key] for key in ("OK", "SKIP", "ERR")}

    def write_csv(fp):
        writer = csv.DictWriter(fp, COLUMNS)
        writer.writeheader()
        writer.writerows(report["details"])

    def write_json(fp):
        json.dump(report, fp, ensure_ascii=False, indent=2, default=str)

    atomic_write(args.output / CSV_NAME, write_csv, "utf-8-sig")
    atomic_write(args.output / SUMMARY_NAME, write_json)
    if args.manifest_json:
        atomic_write(args.manifest_json, write_json)
    print("本轮统计", report["counts"], args.output)


def batch(args, files):
    bridge = bridge_path(args.bridge_dir)
    if not bridge.is_file():
        raise ValueError(f"未找到桥接宏 {bridge}")
    session = Session(bridge, args.session_key)
    report = dict(version=SCRIPT_VERSION, executable=sys.executable, bridge_path=str(bridge),
                  parameters=vars(args), opened=[], details=[], errors=[], restored=False)
    raw = None
    try:
        if session.call("Probe", "") != SCRIPT_VERSION:
            raise RuntimeError("引擎和桥接宏版本不一致")
        report["catia"] = session_info(session)
        report["_protected"] = {p.casefold() for p in report["catia"]["documents"]}
        raw = session.call("SnapshotSettings", "")
        report["settings"] = snapshot(raw)
        for rel in files:
            convert(session, args, rel, report)
    except Exception as exc:
        report["errors"].append(str(exc))
    finally:
        if raw:
            try:
                session.call("RestoreSettings", raw)
                report["after_settings"] = snapshot(session.call("SnapshotSettings", ""))
                report["after_session"] = session_info(session)
                report["restored"] = report["settings"] == report["after_settings"]
                if not report["restored"]:
                    report["errors"].append("CATIA 设置恢复回读不一致")
                if sorted(report["catia"]["documents"]) != sorted(report["after_session"]["documents"]):
                    report["errors"].append("批次前后文档集合变化，请检查会话")
            except Exception as exc:
                report["errors"].append("请核对 CATIA 设置及打开文档 " + str(exc))
        session.stop()
        save_report(args, report)
    for message in report["errors"]:
        print(message, file=sys.stderr)
    return 1 if report["counts"]["ERR"] or report["errors"] else 0


def ask(prompt, default):
    value = input(f"{prompt} [{default}] ").strip().strip('"')
    return value or default


def options():
    p = argparse.ArgumentParser(description="F72 多格式模型静默批量转换导出")
    for flag in ("self-check", "from-catia", "dry-run", "yes"):
        p.add_argument("--" + flag, action="store_true")
    for flag in ("source", "output", "formats", "bridge-dir", "default-source", "manifest-json", "session-key"):
        p.add_argument("--" + flag)
    p.add_argument("--recursive", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
    p.add_argument("--empty-rev-token", default="")
    p.add_argument("--pdf-multisheet", choices=["single", "keep"], default="keep")
    choices = {"layout": ("by-format", "flat", "mirror"), "conflict": ("suffix", "skip", "overwrite"),
               "step_ap": ("keep", "203", "214", "242")}
    for key, values in choices.items():
        p.add_argument("--" + key.replace("_", "-"), choices=values)
    args = p.parse_args()
    if args.self_check:
        return args
    interactive = not (args.yes or args.dry_run)
    if not args.source and interactive:
        args.source = ask("源目录", args.default_source or "")
    if not args.source:
        raise ValueError("请指定 --source 源目录")
    args.source = Path(args.source).resolve()
    if not args.source.is_dir():
        raise ValueError(f"源目录不存在 {args.source}")
    default_out = str(args.source / "F72_Export")
    if not args.output and interactive:
        args.output = ask("输出目录", default_out)
    args.output = Path(args.output or default_out).resolve()
    if args.manifest_json:
        args.manifest_json = Path(args.manifest_json).resolve()
        if args.manifest_json.suffix.lower() != ".json":
            raise ValueError("--manifest-json 需要 .json 文件名")
    if args.recursive is None:
        recurse = ask("递归子目录 y/n", "y").lower() if interactive else "y"
        if recurse not in ("y", "n"):
            raise EOFError
        args.recursive = recurse == "y"
    if not args.formats and interactive:
        args.formats = ask("格式列表或 all/3d/2d", DEFAULT_FORMATS)
    args.formats = formats(args.formats or DEFAULT_FORMATS)
    for key, label in zip(choices, ("归档布局", "冲突策略", "STEP 协议")):
        values = choices[key]
        if getattr(args, key) is None:
            choice = ask(label + " " + "/".join(values), values[0]) if interactive else values[0]
            if choice not in values:
                raise EOFError
            setattr(args, key, choice)
    if not re.fullmatch("[0-9]{8}", args.date):
        raise ValueError("日期应为 YYYYMMDD")
    dt.datetime.strptime(args.date, "%Y%m%d")
    return args


def main():
    args = options()
    if args.self_check:
        return self_check(bridge_path(args.bridge_dir))
    files = scan(args.source, args.recursive)
    kinds = Counter(EXTS[rel.suffix.lower()] for rel in files)
    if not args.yes or args.dry_run:
        print("Dry-Run 预览", args.source, "→", args.output)
        print("递归", args.recursive, "布局", args.layout, "冲突", args.conflict,
              "日期", args.date, "STEP", args.step_ap, "PDF", args.pdf_multisheet)
        for kind, allowed in TYPES.items():
            print(kind, kinds[kind], [f + ("(SKIP)" if kind == "CATProduct" and f == "stl" else "")
                                      for f in args.formats if f in allowed])
        for rel in files[:10]:
            print("  ", rel)
    if not files:
        print("未发现 CATIA 源文档")
    if args.dry_run:
        return 0
    if not args.yes and input("确认导出？[y/N] ").strip().lower() != "y":
        raise EOFError
    return batch(args, files)


if __name__ == "__main__":
    if sys.argv[1:] == ["--com-worker"]:
        worker()
    else:
        for stream in (sys.stdout, sys.stderr):
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        try:
            code = main()
        except (EOFError, KeyboardInterrupt):
            print("已取消")
            sys.exit(0)
        except Exception as error:
            print("F72", error, file=sys.stderr)
            code = 2
        if "--from-catia" in sys.argv and "--yes" not in sys.argv and "--dry-run" not in sys.argv and "--self-check" not in sys.argv:
            try:
                input("按 Enter 关闭窗口")
            except (EOFError, KeyboardInterrupt):
                pass
        sys.exit(code)

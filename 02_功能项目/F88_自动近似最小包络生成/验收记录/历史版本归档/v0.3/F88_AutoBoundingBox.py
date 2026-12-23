"""Find an oriented bounding box in Python and write exact bounds in CATIA V5."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from pycatia import catia
from pywintypes import com_error
from scipy.spatial import ConvexHull, QhullError
from trimesh.bounds import oriented_bounds, oriented_bounds_2D


VERSION = "v0.3"
SPAN_TOLERANCE_MM = 1e-7
KERNEL_SOURCE = Path(__file__).with_suffix(".CATScript")
BRIDGE_NAME = "F88_PythonBridge.CATScript"


def find_basis(points: np.ndarray) -> tuple[np.ndarray, int]:
    """Return a row-wise orthonormal basis and the sampled dimension."""
    if points.ndim != 2 or points.shape[1] != 3 or not len(points):
        raise ValueError("没有可用于搜索姿态的几何点。")
    if not np.isfinite(points).all():
        raise ValueError("采样包含无效坐标。")

    points = np.unique(points, axis=0)
    if len(points) == 1:
        return np.eye(3), 0

    centered = points - points.mean(axis=0)
    # A 3x3 scatter matrix avoids allocating an N-by-N SVD for large meshes.
    _, axes = np.linalg.eigh(centered.T @ centered)
    axes = axes[:, ::-1].T
    spans = np.ptp(centered @ axes.T, axis=0)
    rank = int(np.count_nonzero(spans > SPAN_TOLERANCE_MM))

    if rank == 3:
        hull = ConvexHull(centered)
        transform, extents = oriented_bounds(
            centered[hull.vertices], angle_digits=6, ordered=False
        )
        if np.prod(np.ptp(centered, axis=0)) <= np.prod(extents) * (1.0 + 1e-10):
            return np.eye(3), rank
        basis = transform[:3, :3]
    elif rank == 2:
        transform, _ = oriented_bounds_2D(centered @ axes[:2].T)
        basis = transform[:2, :2] @ axes[:2]
    elif rank == 1:
        direction = axes[0]
        reference = np.eye(3)[np.argmin(np.abs(direction))]
        basis = np.stack((direction, np.cross(direction, reference)))
    else:
        return np.eye(3), rank

    x = basis[0] / np.linalg.norm(basis[0])
    z = np.cross(x, basis[1])
    z /= np.linalg.norm(z)
    return np.stack((x, np.cross(z, x), z)), rank


def _invoke(app, folder: Path, function: str, *args) -> str:
    # Call raw IDispatch to retain the CATVariant return value.
    reply = app.system_service.com_object.ExecuteScript(
        str(folder), 1, BRIDGE_NAME, function, args
    )
    if not isinstance(reply, str) or reply.startswith("Failed:"):
        raise RuntimeError(str(reply) if reply else f"CATIA 调用失败：{function}")
    return reply


def create_box(app, document, target, *, work_parent: Path | None = None) -> dict:
    """Run against a caller-provided CATPart and selection COM objects."""
    started = perf_counter()
    if not KERNEL_SOURCE.is_file():
        raise RuntimeError(f"缺少同目录的 CATIA 宏：{KERNEL_SOURCE.name}")
    with TemporaryDirectory(prefix="F88_Python_", dir=work_parent) as temporary:
        folder = Path(temporary)
        original = KERNEL_SOURCE.read_bytes()
        bridge = BRIDGE.rstrip().replace("\n", "\r\n").encode("ascii")
        (folder / BRIDGE_NAME).write_bytes(original + b"\r\n" + bridge + b"\r\n")
        cloud = folder / "cloud.xyz"
        sampling = _invoke(app, folder, "ExportPythonCloud", document, target, str(cloud))
        points = np.loadtxt(cloud, dtype=np.float64, ndmin=2)
        sampled = perf_counter()
        basis, rank = find_basis(points)
        solved = perf_counter()
        encoded = " ".join(format(float(value), ".17g") for value in basis.flat)
        output = _invoke(app, folder, "WritePythonBox", document, target, encoded)
        written = perf_counter()
    name, *raw_extents = output.split("|")
    return {
        "name": name,
        "extents_mm": tuple(float(value) for value in raw_extents),
        "sample_rank": rank,
        "sample_count": len(points),
        "sampling": sampling,
        "sample_s": sampled - started,
        "solve_s": solved - sampled,
        "write_s": written - solved,
        "total_s": written - started,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=f"F88 方案二 {VERSION}。在 CATIA 中预选一个实体或几何图形集，自动生成近似最小包络。"
    )
    parser.add_argument("--from-catia", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        app = catia()
        document = app.active_document
        if not document.name.lower().endswith(".catpart"):
            raise ValueError("请先激活 CATPart。")
        selection = document.selection
        if selection.count2 != 1:
            raise ValueError("请在 CATIA 结构树中预选一个实体或几何图形集。")
        target = selection.item2(1).value
        answer = input(f"对 {target.name} 自动求包络并写入当前零件？[y/N] ")
        if answer.strip().casefold() not in {"y", "yes", "是"}:
            print("已取消。")
            return 0

        result = create_box(app, document.com_object, target.com_object)
        x, y, z = result["extents_mm"]
        print(f'{result["name"]} · {x:.5f} × {y:.5f} × {z:.5f} mm')
        print(
            f'采样 {result["sample_s"]:.2f} 秒，Python 寻优 {result["solve_s"]:.2f} 秒，'
            f'CATIA 写入 {result["write_s"]:.2f} 秒。'
        )
        return 0
    except EOFError:
        print("已取消。")
        return 0
    except (com_error, RuntimeError, ValueError, OSError, QhullError) as error:
        print(f"F88 运行失败：{error}", file=sys.stderr)
        return 1
    finally:
        if args.from_catia:
            try:
                input("按 Enter 关闭窗口。")
            except (EOFError, KeyboardInterrupt):
                pass


# Append the adapters to a temporary copy of the tested CATScript. CollectCloud,
# MeasureTarget and the result writers remain the same for both implementations.
BRIDGE = r'''
Function ExportPythonCloud(doc, target, cloudPath)
    Dim part, previous, work, folder, fso, file, points, faces, point
    Dim count, faceCount, meshCount, nativeCount, i, problem, cleanup
    If TypeName(target) <> "Body" And TypeName(target) <> "HybridBody" Then
        ExportPythonCloud = "Failed: select a body or geometrical set."
        Exit Function
    End If
    Set part = doc.Part
    Set previous = part.InWorkObject
    Set work = Nothing
    Set file = Nothing
    folder = ""
    ReDim points(255)
    ReDim faces(23)
    count = 0
    faceCount = 0
    meshCount = 0
    nativeCount = 0
    On Error Resume Next
    Set fso = CreateObject("Scripting.FileSystemObject")
    If Err.Number = 0 Then folder = MakeTempFolder(fso)
    If Err.Number = 0 Then Set work = part.HybridBodies.Add()
    If Err.Number = 0 Then work.Name = "F88_PythonAnalysis"
    If Err.Number = 0 Then CollectCloud doc, target, work, fso, folder, points, count, faces, faceCount, meshCount, nativeCount
    If Err.Number = 0 And count = 0 Then Err.Raise 513, , "Empty geometry."
    If Err.Number = 0 Then Set file = fso.CreateTextFile(cloudPath, False, False)
    If Err.Number = 0 Then
        For i = 0 To count-1
            point = points(i)
            file.WriteLine InvariantNumber(point(0)) & " " & InvariantNumber(point(1)) & " " & InvariantNumber(point(2))
            If Err.Number <> 0 Then Exit For
        Next
    End If
    If Err.Number <> 0 Then problem = Err.Description
    Err.Clear
    If Not file Is Nothing Then file.Close
    If Not previous Is Nothing Then part.InWorkObject = previous
    If Err.Number <> 0 Then problem = problem & " Could not finalize sampling: " & Err.Description
    Err.Clear
    cleanup = RemoveCreated(doc, work)
    If folder <> "" Then fso.DeleteFolder folder, True
    If Err.Number <> 0 Then cleanup = cleanup & " Inspect temporary folder: " & folder
    If problem <> "" Or cleanup <> "" Then
        ExportPythonCloud = "Failed: " & problem & cleanup
    Else
        ExportPythonCloud = "WRL sources=" & meshCount & " / native-sampled sources=" & nativeCount
    End If
End Function

Function WritePythonBox(doc, target, encoded)
    Dim part, previous, work, output, params, origin, basis(2), fields
    Dim low(2), high(2), count, sets, label, problem, cleanup, i, stage
    fields = Split(encoded, " ")
    If UBound(fields) <> 8 Then
        WritePythonBox = "Failed: expected nine axis coefficients."
        Exit Function
    End If
    For i = 0 To 2
        basis(i) = Array(MeshNumber(fields(3*i)), MeshNumber(fields(3*i+1)), MeshNumber(fields(3*i+2)))
    Next
    origin = Array(0,0,0)
    count = 0
    Set part = doc.Part
    Set previous = part.InWorkObject
    Set work = Nothing
    Set output = Nothing
    Set params = Nothing
    On Error Resume Next
    stage = "Measure original geometry"
    Set work = part.HybridBodies.Add()
    If Err.Number = 0 Then work.Name = "F88_PythonAnalysis"
    If Err.Number = 0 Then MeasureTarget doc, target, work, origin, basis, low, high, count, False, Empty, Empty
    If Err.Number = 0 And count = 0 Then Err.Raise 513, , "Empty geometry."
    If Err.Number = 0 Then
        stage = "Build result"
        OrderAxes basis, low, high
        Set sets = part.Parameters.RootParameterSet.ParameterSets
    End If
    If Err.Number = 0 Then label = NextLabel(doc, target, sets, low, high)
    If Err.Number = 0 Then Set output = part.HybridBodies.Add()
    If Err.Number = 0 Then output.Name = label
    If Err.Number = 0 Then WriteWire part, output, origin, basis, low, high
    If Err.Number = 0 Then Set params = sets.CreateSet(label)
    If Err.Number = 0 Then WriteSizes params, low, high
    If Err.Number <> 0 Then problem = stage & ": " & Err.Description
    Err.Clear
    If Not previous Is Nothing Then part.InWorkObject = previous
    If Err.Number <> 0 Then problem = problem & " Could not restore active feature: " & Err.Description
    cleanup = RemoveCreated(doc, work)
    If problem <> "" Or cleanup <> "" Then
        cleanup = cleanup & RemoveCreated(doc, params) & RemoveCreated(doc, output)
        WritePythonBox = "Failed: " & problem & cleanup
    Else
        WritePythonBox = label & "|" & InvariantNumber(high(0)-low(0)) & "|" & _
            InvariantNumber(high(1)-low(1)) & "|" & InvariantNumber(high(2)-low(2))
    End If
End Function

Function InvariantNumber(number)
    InvariantNumber = Replace(CStr(number), Mid(CStr(1.5), 2, 1), ".")
End Function
'''


if __name__ == "__main__":
    raise SystemExit(main())

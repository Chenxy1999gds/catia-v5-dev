"""F88 B33 弯管体积下界复核。运行时只读取随附的原几何极值点，依赖 NumPy。

每行前三列为一次 HybridShapeExtremum 的主方向，后六列为原零件上的
最小、最大点坐标（mm）。仅用在几何上取得的点，不要求它们正好是
真实极值点。对这组点的任意包容盒，下界也适用于包住整个零件的盒。
"""
from pathlib import Path

import numpy as np


def lower_bounds(centers, radius, pts):
    """求每个参数子立方体中所有姿态共有的保守体积下界。"""
    x, y, z = centers.T
    rotation = np.array([
        [1+x*x-y*y-z*z, 2*(x*y-z), 2*(x*z+y)],
        [2*(x*y+z), 1-x*x+y*y-z*z, 2*(y*z-x)],
        [2*(x*z-y), 2*(y*z+x), 1-x*x-y*y+z*z]
    ]).transpose(2, 0, 1)
    rotation /= 1 + np.sum(centers**2, axis=1)[:, None, None]
    proj = rotation @ pts.T
    pair = pts[proj.argmax(axis=2)] - pts[proj.argmin(axis=2)]
    width = np.sum(pair*rotation, axis=-1)

    # q = normalize(1,x,y,z) 的微分算子范数至多 1。单位四元数转角加倍，
    # 因此中心到子立方体内任意轴的偏角至多 2*sqrt(3)*radius（小于 pi/2）。
    angle = 2*np.sqrt(3)*radius
    perp = np.sqrt(np.maximum(0, np.sum(pair**2, axis=-1)-width**2))
    # 同一对点在旋转后仍必须同时落在盒中。每轴再减 1e-8 mm 覆盖浮点误差。
    low = width*np.cos(angle)-perp*np.sin(angle)-1e-8
    return np.maximum(0, low).prod(axis=1)


def verify():
    data = np.loadtxt(Path(__file__).with_name("support.txt"))
    assert data.shape == (102, 9) and np.isfinite(data).all()
    # 改变全局参考系仅用于加快分区，与所求下界无关。
    ref = np.array([[-0.92550577, -0.09838435, -0.36573159],
                    [0.02039636, 0.95132099, -0.30752619],
                    [0.3781839, -0.29207686, -0.87844638]])
    q, _ = np.linalg.qr(ref.T)
    pts = np.unique(data[:, 3:].reshape(-1, 3) @ q, axis=0)
    corners = np.array(np.meshgrid(*[[-1, 1]]*3)).reshape(3, -1).T
    # 盒轴可换序、反向。选等价四元数中标量部 w 最大的一个。
    # 再绕任一局部轴转正负 90 度不增大 w，所以 |q_i|/w <= sqrt(2)-1。
    centers = np.zeros((1, 3))
    radius = .414214
    target = 1_278_500.
    total = 0
    for depth in range(25):
        total += len(centers)
        keep = np.concatenate([lower_bounds(batch, radius, pts) <= target
                               for batch in np.array_split(centers, (len(centers)+1023)//1024)])
        centers = centers[keep]
        if not len(centers):
            print(f"通过。检查 {total} 个子域，深度 {depth}，204 个点的包容盒体积大于 {target:,.0f} mm³。")
            return
        if len(centers) > 100_000:
            break
        radius /= 2
        centers = (centers[:, None, :]+radius*corners).reshape(-1, 3)
    raise RuntimeError("仍有未排除的姿态，本轮不能确认下界。")


if __name__ == "__main__":
    verify()

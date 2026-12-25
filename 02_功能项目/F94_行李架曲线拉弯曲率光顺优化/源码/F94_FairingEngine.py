"""F94 • endpoint fairing in absolute coordinates. Distances in mm."""
import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"
import argparse
import json
import math
import sys
import tempfile
import time
from pathlib import Path
from functools import lru_cache
from itertools import product

import numpy as np

VERSION = "v0.2"
BRIDGE = "F94_CatiaBridge.CATScript"
PLANES = ("XY", "ZX")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def step(path, ctrl, degree=None):
    """AP214 wire, one span in production. Multiple spans only for test fixtures."""
    n = degree or len(ctrl)-1
    spans = (len(ctrl)-1)//n
    assert spans*n+1 == len(ctrl)
    mult = ",".join(map(str, [n+1]+[n]*(spans-1)+[n+1]))
    knots = ",".join(f"{i}." for i in range(spans+1))
    ids = ",".join(f"#{100+i}" for i in range(len(ctrl)))
    pts = "\n".join(f"#{100+i}=CARTESIAN_POINT('',("+",".join(f"{v:.14f}" for v in pt)+"));" for i, pt in enumerate(ctrl))
    path.write_text(f"""ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('F94'),'2;1');
FILE_NAME('F94.stp','2026-12-25T00:00:00',('F94'),('F94'),'F94','F94','');
FILE_SCHEMA(('AUTOMOTIVE_DESIGN {{ 1 0 10303 214 1 1 1 1 }}'));
ENDSEC;
DATA;
#1=APPLICATION_CONTEXT('core data for automotive mechanical design processes');
#2=APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#1);
#3=PRODUCT_CONTEXT('',#1,'mechanical');
#4=PRODUCT_DEFINITION_CONTEXT('part definition',#1,'design');
#5=PRODUCT('F94','F94','',(#3));
#6=PRODUCT_DEFINITION_FORMATION('','',#5);
#7=PRODUCT_DEFINITION('design','',#6,#4);
#8=PRODUCT_DEFINITION_SHAPE('','',#7);
#9=SHAPE_DEFINITION_REPRESENTATION(#8,#10);
#10=GEOMETRICALLY_BOUNDED_WIREFRAME_SHAPE_REPRESENTATION('',(#11),#12);
#11=GEOMETRIC_CURVE_SET('',(#17));
#12=(GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#16)) GLOBAL_UNIT_ASSIGNED_CONTEXT((#13,#14,#15)) REPRESENTATION_CONTEXT('','3D'));
#13=(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.));
#14=(NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.));
#15=(NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT());
#16=UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-7),#13,'distance_accuracy_value','');
#17=B_SPLINE_CURVE_WITH_KNOTS('',{n},({ids}),.UNSPECIFIED.,.F.,.F.,({mult}),({knots}),.PIECEWISE_BEZIER_KNOTS.);
{pts}
ENDSEC;
END-ISO-10303-21;
""", encoding="ascii")


def fit_jet(points):
    """Fit y(x),z(x) with fixed origin and compare independent support lengths."""
    u = points[1:, 0]-points[0, 0]
    d = points[1:, 1:]-points[0, 1:]
    models = []
    for fraction in (1., .78, .59, .45, .33, .25, .18):
        m = np.searchsorted(np.linalg.norm(points[1:]-points[0], axis=1),
                            fraction*np.linalg.norm(points[-1]-points[0])+1e-9)
        if m < 12 or abs(u[m-1]) < 3 or np.any(np.diff(points[:m+1, 0])*u[m-1] <= 0):
            continue
        scale = u[m-1]
        x = u[:m]/scale
        basis = x[:, None]**np.arange(1, 7)
        w = 1/(1+3*x[:, None]**2)
        c = np.linalg.lstsq(w*basis, w*d[:m], rcond=None)[0]
        residual = abs(basis@c-d[:m]).max()
        jet = c[:3]*(np.array([1, 2, 6])/scale**np.arange(1, 4))[:, None]
        if residual < .001:
            models.append((jet, residual, scale))
    for (a, r, length), (b, r2, _) in zip(models, models[1:]):
        diff = abs(a-b)
        if np.all(diff < np.array([3e-5, 5e-6, 8e-7])[:, None]+.025*abs(a)):
            return a, dict(residual_mm=float(r), window_dx=float(length), cross_error=diff.tolist())
    raise ValueError("点 A 保留侧微分不稳定或过短，请移开接缝、拐点或 X 驻点")


def basis(n, t):
    i = np.arange(n+1)
    t = t[..., None]
    return t**i*(1-t)**(n-i)*np.array([math.comb(n, k) for k in i])


@lru_cache(None)
def matrix(n, count, order=0):
    return basis(n-order, np.linspace(0, 1, count)) @ (
        np.diff(np.eye(n+1), n=order, axis=0)*math.prod(range(n-order+1, n+1)))


def boundary(x, end, anchor, jet):
    n = len(x)-1
    p = np.zeros((n+1, 3))
    p[:, 0] = x
    p[0], p[-1] = end, anchor
    dx, ddx, dddx = (np.diff(x, i)[-1]*math.prod(range(n-i+1, n+1)) for i in (1, 2, 3))
    a, b, c = jet
    p[-2, 1:] = anchor[1:] - a*dx/n
    p[-3, 1:] = 2*p[-2, 1:]-anchor[1:]+(b*dx**2+a*ddx)/(n*(n-1))
    p[-4, 1:] = (anchor[1:]-3*p[-2, 1:]+3*p[-3, 1:] -
                 (c*dx**3+3*b*dx*ddx+a*dddx)/(n*(n-1)*(n-2)))
    return p


def curvature(d1, d2, d3):
    x, v = d1[..., :1], d1[..., 1:]
    xx, vv = d2[..., :1], d2[..., 1:]
    q = x*x+v*v
    cross = x*vv-v*xx
    return (cross/(q*np.sqrt(q)),
            ((x*d3[..., 1:]-v*d3[..., :1])*q-3*cross*(x*xx+v*vv))/(q*q*q))


def comb(p, samples):
    return curvature(*(matrix(p.shape[-2]-1, samples, i)@p for i in (1, 2, 3)))


def changes(v, tol):
    signs = np.where(abs(v) <= tol, 0, np.sign(v))
    # Count across (possibly contiguous) zeros as well.
    idx = np.arange(1, signs.shape[-2]+1)[:, None]
    last = np.maximum.accumulate(np.where(signs != 0, idx, 0), axis=-2)
    prev = np.take_along_axis(signs, np.maximum(last[..., :-1, :]-1, 0), axis=-2)
    return (prev * signs[..., 1:, :] < 0).sum(axis=-2)


def valid(k, dk, opt):
    return ((np.min(k*opt['sign'], axis=-2) >= -1e-13) &
            (abs(k).max(axis=-2) <= 1/opt['radius']) &
            (abs(dk).max(axis=-2) <= opt['rate']) &
            (changes(dk, 1e-14) <= opt['extrema']))


def describe(k, dk):
    out = {}
    for j, name in enumerate(PLANES):
        peak = float(abs(k[:, j]).max())
        out[name] = dict(reversals=int(changes(k, 1e-12)[j]), extrema=int(changes(dk, 1e-14)[j]),
                         min_radius=1/peak if peak > 1e-15 else None, max_dkds=float(abs(dk[:, j]).max()),
                         comb=k[:, j].tolist())
    return out


def original_comb(q):
    # Local sixth degree fits in arc fraction, shifted at each point, including both ends.
    jets = []
    for i in range(len(q)):
        start = max(0, min(i-5, len(q)-11))
        u = np.arange(start, start+11)-i
        c = np.polynomial.polynomial.polyfit(u, q[start:start+11]-q[i], 6)
        jets.append(c[1:4]*np.array([1, 2, 6])[:, None])
    return curvature(*np.array(jets).transpose(1, 0, 2))


def resample(q, count=801):
    # Cubic Hermite interpolant of samples at equal arc intervals.
    v = np.gradient(q, axis=0, edge_order=2)
    u = np.linspace(0, len(q)-1, count)
    i = np.minimum(u.astype(int), len(q)-2)
    t = (u-i)[:, None]
    return (q[i]+t*(v[i]+t*((3-2*t)*(q[i+1]-q[i])+(t-2)*v[i]+(t-1)*v[i+1])))


def nearest(a, b):
    """Exact nearest segment distances. Monotone X bounds prune nonlocal segments."""
    direction = np.sign(b[-1, 0]-b[0, 0])
    x = b[:, 0]*direction
    ax = a[:, 0]*direction
    idx = np.clip(np.searchsorted(x, ax)-1, 0, len(b)-2)
    delta = np.diff(b, axis=0)
    def residual(i, points):
        diff = points-b[i]
        v = delta[i]
        t = np.clip((diff*v).sum(-1)/(v*v).sum(-1), 0, 1)
        return diff-t[..., None]*v
    r = residual(idx, a)
    dist = np.linalg.norm(r, axis=1)
    lo = np.maximum(np.searchsorted(x, ax-dist)-1, 0)
    hi = np.minimum(np.searchsorted(x, ax+dist, side="right"), len(b)-1)
    for s in range(0, len(a), 128):
        f = slice(s, s+128)
        grid = np.minimum(lo[f, None]+np.arange(max(1, (hi[f]-lo[f]).max())), len(b)-2)
        all_r = residual(grid, a[f, None])
        r[f] = all_r[np.arange(len(grid)), np.argmin((all_r**2).sum(-1), axis=1)]
    return r


def deviation(a, b):
    ab, ba = nearest(a, b), nearest(b, a)
    r = np.vstack([ab, ba])
    d = np.linalg.norm(r, axis=1)
    return dict(max_mm=float(d.max()), rms_mm=float(np.sqrt(np.mean(d**2))),
                forward=float(d[:len(ab)].max()), backward=float(d[len(ab):].max()),
                y_mm=float(abs(r[:, 1]).max()), z_mm=float(abs(r[:, 2]).max()))


def distributions(n):
    # Stratified starts plus both directions of endpoint clustering.
    rng = np.random.default_rng(940+n)
    for f in (0, .25, -.25, .58, -.58, .95, -.95, 1.45, -1.45):
        w = np.exp(np.linspace(-f, f, n))
        yield .04+(1-.04*n)*w/w.sum()
    m = 26
    for w in np.stack([rng.permutation(m)+rng.random(m) for _ in range(n)], axis=1):
        yield .04+(1-.04*n)*w/w.sum()


def at_x(p, x):
    n = len(p)-1
    t = (x-p[0, 0])/(p[-1, 0]-p[0, 0])
    for _ in range(7):
        t = np.clip(t-(basis(n, t)@p[:, 0]-x)/(basis(n-1, t)@np.diff(p[:, 0])*n), 0, 1)
    return basis(n, t)


def seed(n, w, q, jet, opt):
    x = q[0, 0]+(q[-1, 0]-q[0, 0])*np.r_[0, np.cumsum(w)]
    p = boundary(x, q[0], q[-1], jet)
    sl = slice(1, n-3)
    b = at_x(p, q[:, 0])
    free = b[:, sl]
    d = q[:, 1:]-b@p[:, 1:]
    fit = np.linalg.lstsq(free, d, rcond=None)[0]
    scale = np.maximum(abs(d-free@fit).max(0), .004)/free.max(0)[:, None]
    grid = np.r_[0., np.geomspace(.025, 6, 9), -np.geomspace(.025, 6, 9)]
    steps = (grid[:, None] if n == 5 else np.stack(np.meshgrid(grid, grid), -1).reshape(-1, 2))
    best = fit
    for pass_id in range(4):
        moves = steps if pass_id == 0 else np.array(list(product([-1, 0, 1], repeat=n-4)))
        choices = best+scale*moves[..., None]*(1 if not pass_id else .4**pass_id)
        batch = np.tile(p, (len(choices), 1, 1))
        batch[:, sl, 1:] = choices
        k, dk = comb(batch, 61 if not pass_id else 101)
        ok = valid(k, dk, opt)
        if not ok.any(0).all():
            return None
        error = free@choices-d
        score = abs(error).max(1)+.015*np.sqrt((error**2).mean(1))
        best = choices[np.where(ok, score, np.inf).argmin(0), :, np.arange(2)].T
    p[sl, 1:] = best
    if valid(*comb(p, 401), opt).all():
        return p


def critical_grid(p):
    """Add all stationary candidates for signed curvature and rate to the dense audit."""
    from numpy.polynomial import Polynomial as Poly
    n = len(p)-1
    # Centered power basis reduces cancellation near the two ends.
    u = Poly([.5, .5])
    pol = [sum(float(v)*math.comb(n, i)*u**i*(1-u)**(n-i)
               for i, v in enumerate(col-col[0])).deriv() for col in p.T]
    x = pol[0]
    grid = list(np.linspace(0, 1, 401))
    for v in pol[1:]:
        q = x*x+v*v
        c = x*v.deriv()-v*x.deriv()
        g = c.deriv()*q-1.5*c*q.deriv()
        for polynomial in (g, g.deriv()*q-3*g*q.deriv()):
            for root in polynomial.roots():
                if abs(root.imag) < 1e-6 and -1 < root.real < 1:
                    grid.append((1+root.real)/2)
    t = np.unique(grid)
    t = np.sort(np.r_[t, .5*(t[1:]+t[:-1])])
    return curvature(*(basis(n-i, t)@np.diff(p, i, axis=0)*math.prod(range(n-i+1, n+1))
                       for i in (1, 2, 3)))


def fast_score(p, q, opt):
    k, dk = comb(p, 151)
    if not valid(k, dk, opt).all():
        return np.inf
    n = len(p)-1
    path = matrix(n, 241)@p
    slope = matrix(n, 241, 1)@p
    sign = np.sign(q[-1, 0]-q[0, 0])
    i = np.clip(np.searchsorted(sign*path[:, 0], sign*q[:, 0])-1, 0, len(path)-2)
    # Newton projection using cubic Hermite evaluation on a fine parameter grid.
    f = ((q[:, 0]-path[i, 0])/(path[i+1, 0]-path[i, 0]))[:, None]
    a, b = slope[i]/240, slope[i+1]/240
    r = path[i]-q+f*(a+f*((3-2*f)*(path[i+1]-path[i])+(f-2)*a+(f-1)*b))
    tangent = a+f*(b-a)
    r -= tangent*((r*tangent).sum(1)/(tangent*tangent).sum(1))[:, None]
    d2 = (r*r).sum(1)
    return math.sqrt(d2.max())+.012*math.sqrt(d2.mean())+1e5*(dk*dk).mean()*abs(p[-1, 0]-p[0, 0])


def refine(start, q, jet, opt):
    n = len(start)-1
    sl = slice(1, n-3)
    span = q[-1, 0]-q[0, 0]
    def pack(p):
        return np.r_[np.diff(p[:, 0])[:-1]/span, p[sl, 1:].ravel()]
    def unpack(z):
        w = np.r_[z[:n-1], 1-z[:n-1].sum()]
        if w.min() < .04-1e-14:
            return None
        p = boundary(q[0, 0]+span*np.r_[0, np.cumsum(w)], q[0], q[-1], jet)
        p[sl, 1:] = z[n-1:].reshape(-1, 2)
        return p
    z = pack(start)
    best = fast_score(start, q, opt)
    bestp = start
    # Re-fit the free ordinates for perturbations in X to precondition the search.
    def adjustment(p):
        b = at_x(p, q[:, 0])
        return np.linalg.lstsq(b[:, sl], q[:, 1:]-b@p[:, 1:], rcond=None)[0].ravel()
    directions = np.eye(len(z))
    directions[:n-1] *= .012
    correction = adjustment(start)
    for j in range(n-1):
        dz = np.eye(len(z))[j]*1e-5
        probe = unpack(z+dz)
        if probe is not None:
            directions[j, n-1:] = (adjustment(probe)-correction)*1200
    directions[n-1:] *= max(.002, min(best, 3))
    scale = 1.
    for _ in range(20):
        origin = z.copy()
        for direction in directions:
            for sign in (1, -1):
                trial = z+direction*scale*sign
                p = unpack(trial)
                if p is None:
                    continue
                score = fast_score(p, q, opt)
                if score < best and valid(*comb(p, 401), opt).all():
                    best, bestp, z = score, p, trial
                    break
        if np.array_equal(origin, z):
            scale *= .45
        else:
            p = unpack(2*z-origin)
            if p is not None:
                score = fast_score(p, q, opt)
                if score < best and valid(*comb(p, 401), opt).all():
                    best, bestp, z = score, p, 2*z-origin
        if scale < .001:
            break
    # Finish the joint search with both directions of point-to-polyline projection.
    original = resample(q, 601)
    def full(p):
        if p is None or not valid(*comb(p, 401), opt).all():
            return np.inf
        dev = deviation(original, matrix(n, 601)@p)
        dk = comb(p, 151)[1]
        return dev['max_mm']+.012*dev['rms_mm']+1e5*float((dk*dk).mean())*abs(span)
    cost = full(bestp)
    for delta in (.04, .008):
        for direction in directions:
            for sense in (-1, 1):
                trial = z+delta*sense*direction
                p = unpack(trial)
                value = full(p)
                if value < cost:
                    cost, bestp, z = value, p, trial
    return bestp


def solve_degree(n, q, jet, opt, dense):
    seeds = [p for w in distributions(n) if (p := seed(n, w, q, jet, opt)) is not None]
    seeds.sort(key=lambda p: fast_score(p, q, opt))
    pool = [refine(p, q, jet, opt) for p in seeds[:3]]+seeds[:4]
    pool.sort(key=lambda p: fast_score(p, q, opt))
    choices = []
    for p in pool:
        if not valid(*critical_grid(p), opt).all():
            continue
        dev = deviation(dense, matrix(n, len(dense))@p)
        k, dk = comb(p, 401)
        energy = float((dk*dk).mean())*abs(p[-1, 0]-p[0, 0])
        score = dev['max_mm']+.012*dev['rms_mm']+1e5*energy
        choices.append((score, p, dev))
        if len(choices) == 3:
            break
    if choices:
        _, p, dev = min(choices, key=lambda o: o[0])
        return p, dev


def continuity(p, q, jet):
    v = [matrix(len(p)-1, 2, j)[-1]@p for j in (1, 2, 3)]
    target = [np.r_[1, jet[0]]*np.sign(v[0][0]), np.r_[0, jet[1]], np.r_[0, jet[2]]*np.sign(v[0][0])]
    k, dk = curvature(*v)
    k0, dk0 = curvature(*target)
    angle = math.degrees(math.atan2(np.linalg.norm(np.cross(v[0], target[0])), v[0]@target[0]))
    return dict(endpoint=float(np.linalg.norm(p[0]-q[0])), G0=float(np.linalg.norm(p[-1]-q[-1])),
                G1_deg=angle, G2_abs=abs(k-k0).tolist(), G3_abs=abs(dk-dk0).tolist(),
                G2_relative=(abs(k-k0)/np.maximum(abs(k0), 1e-12)).tolist(),
                reference_k=k0.tolist(), reference_dkds=dk0.tolist())


def solve(q, tail, radius=(250, 250), max_dkds=None, target=1., extrema=1, degree=0,
          output_extrapol=False, extension=100.):
    start = time.perf_counter()
    require(degree in (0, 5, 6) and extrema in (0, 1), "请检查阶次和单调性")
    require(len(radius) == 2 and all(math.isfinite(v) and v > 0 for v in (*radius, target, extension)) and
            (max_dkds is None or (math.isfinite(max_dkds) and max_dkds > 0)), "半径、变化率、偏差目标及延伸长度须为正数")
    s = np.sign(q[-1, 0]-q[0, 0])
    require(np.min(np.diff(q[:, 0])*s) > 1e-8, "待调段沿绝对 X 方向不严格单调，存在折返或垂直段")
    require(s*(tail[1, 0]-tail[0, 0]) > 0, "点 A 附近 X 方向折返")
    jet, fit = fit_jet(tail)
    k = s*jet[1]/(1+jet[0]**2)**1.5
    chord = q[0, 1:]+np.outer((q[:, 0]-q[0, 0])/(q[-1, 0]-q[0, 0]), q[-1, 1:]-q[0, 1:])
    sign = np.where(abs(k) >= 1e-6, np.sign(k), s*np.sign((chord-q[:, 1:]).mean(0)))
    sign[sign == 0] = 1
    opt = dict(radius=np.array(radius), rate=max_dkds if max_dkds is not None else np.inf,
               extrema=extrema, sign=sign)
    dense = resample(q, 1601)
    require(np.min(s*np.diff(dense[:, 0])) > 0, "待调段 X 方向存在折返")
    candidates = {}
    for n in ([degree] if degree else [5, 6]):
        result = solve_degree(n, q, jet, opt, dense)
        if result:
            candidates[n] = result
    require(candidates, "未找到满足硬约束的解，请检查点 A 保留侧曲率、变化率及主弯方向，尝试移动点 A")
    costs = {n: dev["max_mm"] for n, (p, dev) in candidates.items()}
    n = next(iter(candidates))
    if len(costs) == 2 and costs[5] > .05 and costs[5]-costs[6] > min(.05, .1*costs[6]):
        n = 6
    p, dev = candidates[n]
    excess = dev['max_mm'] > target
    plane = "XY" if dev["y_mm"] > dev["z_mm"] else "ZX"
    before = describe(*original_comb(q))
    after = describe(*comb(p, 401))
    # Plot the two combs against the same absolute-X progress, independent of pole spacing.
    xx = matrix(n, 401)@p[:, 0]
    for name in PLANES:
        before[name]['progress'] = ((q[:, 0]-q[0, 0])/(q[-1, 0]-q[0, 0])).tolist()
        after[name]['progress'] = ((xx-xx[0])/(xx[-1]-xx[0])).tolist()
        after[name]['rate_gain'] = before[name]['max_dkds']/max(1e-30, after[name]['max_dkds'])
    reason = ""
    if excess:
        reason = (f"{plane} 偏差主导，原段反弯 {before[plane]['reversals']} 次、极值 {before[plane]['extrema']} 个。"
                  f"在 G3、无反弯、极值和半径约束下当前最优 {dev['max_mm']:.4f} mm 超出目标，"
                  "禁止写入。建议向内移动点 A 后重试。")
    return dict(version=VERSION, degree=n, spans=1, poles=p.tolist(), deviation=dev, fit=fit,
                jet=jet.tolist(), continuity=continuity(p, q, jet), before=before, after=after,
                best_by_degree=costs, exceeds_target_dev=bool(excess), bottleneck=reason,
                seconds=time.perf_counter()-start, sign=sign.tolist(), target=target,
                radius=list(radius), max_dkds=max_dkds, extrema=extrema,
                extension=extension if output_extrapol else 0)


def session(token):
    """The initiating CATScript supplies the exact document and selected COM identities."""
    import pythoncom
    import win32com.client
    require(token and token.is_file() and token.read_bytes() == b'F94', '缺少 F94 会话凭据，请从入口宏启动')
    ready = Path(str(token)+".ready")
    bag = win32com.client.Dispatch("Scripting.Dictionary")
    rot = pythoncom.GetRunningObjectTable()
    ticket = rot.Register(1, bag._oleobj_, pythoncom.CreateFileMoniker(str(token)))
    try:
        ready.touch(exist_ok=False)
        limit = time.monotonic()+35
        while not bag.Exists("app"):
            pythoncom.PumpWaitingMessages()
            time.sleep(.03)
            require(time.monotonic() < limit, "等待 CATIA 会话超时")
        return tuple(bag.Item(key) for key in ("app", "doc", "curve", "anchor", "endpoint"))
    finally:
        rot.Revoke(ticket)
        ready.unlink(missing_ok=True)
        token.unlink(missing_ok=True)


class Job:
    def __init__(self, args):
        self.folder = args.bridge_dir
        self.app, self.doc, *self.items = session(args.session)
        self.source = self.call("Sample")
        fields = self.source.split("|")
        self.q, self.tail = (np.fromstring(f.replace(";", ","), sep=",").reshape(-1, 3) for f in fields[:2])
        require(self.q.shape == (141, 3) and self.tail.shape == (65, 3), "曲线采样不完整")

    def call(self, name, *extra):
        require(self.app.ActiveDocument._oleobj_ == self.doc._oleobj_, "活动文档已变更，请切回原件并重新预览")
        value = self.app.SystemService.ExecuteScript(str(self.folder), 1, BRIDGE, name, (*self.items, *extra))
        require(isinstance(value, str) and value, "CATIA 桥接没有返回有效结果")
        require(not value.startswith("ERROR|"), value[6:])
        return value

    def write(self, report):
        require(not report["exceeds_target_dev"], report["bottleneck"])
        require(self.call("Sample") == self.source, "预览后输入曲线发生变化，请重新运行宏")
        with tempfile.TemporaryDirectory(prefix="F94_wire_") as directory:
            path = Path(directory)/"F94.stp"
            step(path, report['poles'])
            values = self.call("WriteResult", str(path), float(report["extension"])).split("|")
            report["catia"] = dict(zip(("index", "blue", "kept", "join", "endpoint", "G0"), map(float, values)))


def format_radius(v):
    return "∞" if v is None else f"{v:.2f}"


def panel(job):
    import tkinter as tk
    from tkinter import ttk, messagebox
    root = tk.Tk()
    root.withdraw()
    root.title("F94  ·  行李架曲线拉弯光顺   "+VERSION)
    root.option_add("*Font", ("Microsoft YaHei UI", 9))
    root.configure(background="#f3f6fa")
    root.columnconfigure(0, weight=1)
    main = ttk.Frame(root, padding=14)
    main.grid(sticky="nsew")
    main.columnconfigure(1, weight=1)
    form = ttk.Frame(main)
    form.grid(row=0, column=0, sticky="nsw", padx=(0, 16))
    results = ttk.Frame(main)
    results.grid(row=0, column=1, sticky="nsew")
    separate, extend = tk.BooleanVar(), tk.BooleanVar()
    variables = []
    def entry(row, label, default):
        ttk.Label(form, text=label).grid(row=row, column=0, sticky="w", pady=4)
        variable = tk.StringVar(value=default)
        variables.append(variable)
        box = ttk.Entry(form, textvariable=variable, width=10)
        box.grid(row=row, column=1, sticky="ew")
        return variable, box
    ttk.Label(form, text="拉弯工艺约束", font=("Microsoft YaHei UI", 12, "bold")).grid(row=0, columnspan=2, sticky="w")
    xy, _ = entry(1, "最小半径 / XY (mm)", "250")
    ttk.Checkbutton(form, text="单独设置 ZX 半径", variable=separate).grid(row=2, columnspan=2, sticky="w")
    zx, zxbox = entry(3, "ZX 半径 (mm)", "250")
    rate, _ = entry(4, "|dκ/ds| 上限 (mm⁻²)  ", "")
    ttk.Label(form, text="留空即不限", foreground="#556779").grid(row=5, columnspan=2, sticky="w")
    dev, _ = entry(6, "偏差目标 (mm)", "1.0")
    def combo(row, values):
        value = tk.StringVar(value=values[0])
        variables.append(value)
        box = ttk.Combobox(form, textvariable=value, values=values, state="readonly", width=28)
        box.grid(row=row, columnspan=2, sticky="ew", pady=6)
        return box
    mode = combo(7, ["允许 ≤1 个平滑单峰或单谷", "严格单调（0 极值）"])
    degree = combo(8, ["自动（5 阶优先 → 6 阶兜底）", "固定 5 阶", "固定 6 阶"])
    ttk.Checkbutton(form, text="额外输出端部曲率延伸检查线", variable=extend).grid(row=9, columnspan=2, sticky="w")
    length, lenbox = entry(10, "延伸长度 (mm)", "100")
    out = tk.StringVar(value="设置参数后点击「计算预览」。")
    ttk.Label(results, textvariable=out, justify="left", width=72).pack(anchor="w")
    graph = tk.Canvas(results, width=530, height=235, background="white", highlightthickness=0)
    graph.pack(pady=(10, 0))
    status = tk.Label(main, foreground="#285577", wraplength=770, anchor="w", justify="left")
    status.grid(row=1, column=0, columnspan=2, sticky="ew", pady=6)
    actions = ttk.Frame(main)
    actions.grid(row=2, columnspan=2, sticky="e")
    current = {}
    def reset(*_):
        current.clear()
        zxbox.configure(state="normal" if separate.get() else "disabled")
        lenbox.configure(state="normal" if extend.get() else "disabled")
        write.configure(state="disabled")
        graph.delete("all")
        out.set("设置参数后点击「计算预览」。")
        status.configure(text="预览不改模。红色为原线，蓝色为单段候选线。", fg="#285577")
    def preview():
        reset()
        try:
            status.configure(text="正在搜索可行解并复核曲率…")
            root.update_idletasks()
            r = solve(job.q, job.tail, (float(xy.get()), float(zx.get() if separate.get() else xy.get())),
                      float(rate.get()) if rate.get().strip() else None, float(dev.get()), 1-mode.current(),
                      [0,5,6][degree.current()], extend.get(), float(length.get()) if extend.get() else 100.)
            d, g = r["deviation"], r["continuity"]
            lines = [f"{r['degree']} 阶  ·  1 段     双向法向偏差 (mm)     原线基准 0 → 候选值",
                     f"最大 {d['max_mm']:.5f}    RMS {d['rms_mm']:.5f}    Y {d['y_mm']:.5f}    Z {d['z_mm']:.5f}",
                     f"端点 G0 {g['endpoint']:.1e}    A 点 G0 {g['G0']:.1e}    G1 {g['G1_deg']:.2e}°",
                     f"拟合基准 G2 最大差 {max(g['G2_abs']):.2e}    G3 最大差 {max(g['G3_abs']):.2e}"]
            for j, name in enumerate(PLANES):
                a, b = (r[key][name] for key in ('before', 'after'))
                lines += [f"{name}    反弯 {a['reversals']} → {b['reversals']}    极值 {a['extrema']} → {b['extrema']}    Rmin {format_radius(a['min_radius'])} → {format_radius(b['min_radius'])}",
                          f"峰值 |dκ/ds|   {a['max_dkds']:.3e} → {b['max_dkds']:.3e}    改善 {b['rate_gain']:.2f} 倍"]
                origin = 58+118*j
                graph.create_line(45, origin, 520, origin, fill="#bccad5")
                graph.create_text(23, origin, text=name)
                scale = 47/max(1e-15, max(abs(x) for x in a['comb']+b['comb']))
                for obj, color in ((a, "#ce4747"), (b, "#0070ff")):
                    points = [(45+470*x, origin-k*scale) for x, k in zip(obj['progress'], obj['comb'])]
                    for x, y in points[::max(1, len(points)//45)]:
                        graph.create_line(x, origin, x, y, fill=color)
                    graph.create_line(*points, fill=color, width=2)
            out.set("\n".join(lines))
            current.update(r)
            if r['exceeds_target_dev']:
                status.configure(text=r["bottleneck"], fg="#ba2714")
            else:
                status.configure(text="通过硬约束与偏差检查。红色为原线，蓝色为候选线。写入后请检查并自行保存。", fg="#176443")
                write.configure(state="normal")
        except Exception as exc:
            status.configure(text="请检查参数或输入曲线。"+str(exc), fg="#ba2714")
    def commit():
        write.configure(state="disabled")
        try:
            job.write(current)
            c = current['catia']
            messagebox.showinfo("F94", f"已生成结果集 {int(c['index'])}，整线 {c['join']:.4f} mm。\n端点误差 {c['endpoint']:.2e} mm，点 A 误差 {c['G0']:.2e} mm。请检查并自行保存。")
            root.destroy()
        except Exception as exc:
            status.configure(text=str(exc), fg="#ba2714")
    ttk.Button(actions, text="取消", command=root.destroy).pack(side="left", padx=6)
    ttk.Button(actions, text="计算预览", command=preview).pack(side="left", padx=6)
    write = ttk.Button(actions, text="写入 CATIA", command=commit)
    write.pack(side="left")
    for var in variables+[extend, separate]:
        var.trace_add("write", reset)
    reset()
    root.bind("<Escape>", lambda _: root.destroy())
    def present():
        # The launcher hides the console. Raise the panel briefly, then restore ordinary Z order.
        root.deiconify()
        root.lift()
        root.attributes("-topmost", True)
        root.focus_force()
        root.after(650, lambda: root.attributes("-topmost", False))

    root.update_idletasks()
    root.after_idle(present)
    root.mainloop()


def main():
    parser = argparse.ArgumentParser(description="F94 单段曲率光顺")
    mode = parser.add_mutually_exclusive_group(required=True)
    for flag in ("self-check", "headless", "from-catia"):
        mode.add_argument("--"+flag, action="store_true")
    frozen = getattr(sys, "frozen", False)
    home = Path(sys.executable).resolve().parents[2] if frozen else Path(__file__).resolve().parent
    if frozen and not (home/BRIDGE).exists():
        home = home/"源码"
    parser.add_argument("--bridge-dir", type=Path, default=home)
    parser.add_argument("--session", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--radius", nargs="+", type=float, default=[250.])
    parser.add_argument("--target", type=float, default=1.)
    parser.add_argument("--max-dkds", type=float)
    parser.add_argument("--degree", type=int, default=0)
    parser.add_argument("--extrema", type=int, default=1)
    parser.add_argument("--output-extrapol", action="store_true")
    parser.add_argument("--extension", type=float, default=100.)
    args = parser.parse_args()
    try:
        require((args.bridge_dir/BRIDGE).is_file(), "缺少 CATIA 桥接宏，请完整解压")
        if args.self_check:
            import tkinter
            import win32com.client
            import pythoncom
            r = dict(version=VERSION, frozen=frozen, engine=sys.executable, numpy=np.__version__,
                     tcl=tkinter.Tcl().eval('info patchlevel'), bridge=str(args.bridge_dir/BRIDGE))
            require(np.allclose(matrix(6, 401).sum(axis=1), 1), "Bernstein 自检失败")
            win32com.client.Dispatch("Scripting.Dictionary")
        else:
            job = Job(args)
            if args.from_catia:
                panel(job)
                return 0
            r = solve(job.q, job.tail, args.radius*2 if len(args.radius)==1 else args.radius,
                      args.max_dkds, args.target, args.extrema, args.degree, args.output_extrapol, args.extension)
            r["samples"] = job.q.tolist()
            r["retained"] = job.tail.tolist()
            if args.write and not r['exceeds_target_dev']:
                job.write(r)
        r["ok"] = True
    except Exception as exc:
        r = dict(ok=False, error="F94 处理失败："+str(exc))
        if args.from_catia:
            from tkinter import messagebox
            messagebox.showerror("F94 "+VERSION, r["error"]+"\n请确认选取顺序为曲线、分界点 A、端点，且原零件仍为活动文档。")
    text = json.dumps(r, ensure_ascii=False, allow_nan=False)
    if args.json:
        args.json.write_text(text, encoding="utf-8")
    elif sys.stdout:
        sys.stdout.buffer.write(text.encode("utf-8")+b"\n")
    return 0 if r["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())


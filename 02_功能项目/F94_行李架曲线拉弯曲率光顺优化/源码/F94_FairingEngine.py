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

VERSION = "v0.5"
PROFILES = ("default", "min-deviation")
TITLES = {
    "default": "F94  ·  行李架曲线拉弯光顺   "+VERSION,
    "min-deviation": "F94  ·  Curve Fairing (MinDeviation / v0.3)   "+VERSION,
}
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
    """Select a stable local pair, excluding far vertices and windows spanning a seam."""
    u = points[1:, 0]-points[0, 0]
    d = points[1:, 1:]-points[0, 1:]
    models = []
    for m in (16, 20, 24, 28, 32, 36, 40, 45, 50, 56, 62, 64):
        if len(u) < m or abs(u[m-1]) < 3 or np.any(np.diff(points[:m+1, 0])*u[m-1] <= 0):
            continue
        scale = u[m-1]
        x = u[:m]/scale
        b = x[:, None]**np.arange(1, 7)
        w = 1/(1+2*x[:, None]**2)
        c = np.linalg.lstsq(w*b, w*d[:m], rcond=None)[0]
        residual = float(abs(b@c-d[:m]).max())
        jet = c[:4]*(np.array([1, 2, 6, 24])/scale**np.arange(1, 5))[:, None]
        models.append((jet, residual, scale, m))
    pairs = []
    for (a, ra, length, count), (b, rb, other, _) in zip(models, models[1:]):
        diff = abs(a-b)
        tol = np.array([2e-6, 2e-7, 2e-8, 2e-9])[:, None]+.03*np.maximum(abs(a),abs(b))
        if max(ra,rb) >= .001 or np.any(diff[:3] > tol[:3]):
            continue
        # Balance measured stability and conditioning (tiny supports amplify coordinate noise).
        quality = (np.max(diff/tol) + max(ra,rb)/1e-5
                   + .00025*((abs(length)/32)**2+(22/abs(length))**4))
        pairs.append((float(quality),a,ra,length,other,count,diff,b))
    require(pairs, "点 A 保留侧微分不稳定或过短，请移开接缝、拐点或 X 驻点")
    _,jet,residual,length,other,count,diff,neighbor = min(pairs,key=lambda z:z[0])
    # Use the adjacent supports to damp fourth-order sensitivity without relaxing the G3 jet.
    jet = jet.copy()
    jet[3] = .5*(jet[3]+neighbor[3])
    direction = np.sign(length)
    vectors = [np.r_[float(i==1),jet[i-1]]*direction**i for i in range(1,5)]
    accel = curvature(*vectors)[2]
    return jet[:3], dict(residual_mm=residual, window_dx=float(length), cross_dx=float(other),
                         count=count+1, cross_error=diff.tolist(), fourth=jet[3].tolist(),
                         d2k_ret_A=accel.tolist())


def basis(n, t):
    i = np.arange(n+1)
    t = t[..., None]
    return t**i*(1-t)**(n-i)*np.array([math.comb(n, k) for k in i])


@lru_cache(None)
def matrix(n, count, order=0):
    return basis(n-order, np.linspace(0, 1, count)) @ (
        np.diff(np.eye(n+1), n=order, axis=0)*math.prod(range(n-order+1, n+1)))


def curvature(d1, d2, d3, d4=None):
    """Signed projected derivatives in arc length. Q=|P'|², D=Q'/2, C=det(P',P'')."""
    x, v = d1[..., :1], d1[..., 1:]
    xx, vv = d2[..., :1], d2[..., 1:]
    xxx, vvv = d3[..., :1], d3[..., 1:]
    q = x*x+v*v
    speed = np.sqrt(q)
    dot = x*xx+v*vv
    cross = x*vv-v*xx
    cp = x*vvv-v*xxx
    g = cp*q-3*cross*dot
    k, dk = cross/(q*speed), g/(q*q*q)
    if d4 is None:
        return k, dk
    cpp = xx*vvv-vv*xxx + x*d4[..., 1:]-v*d4[..., :1]
    dotp = xx*xx+vv*vv+x*xxx+v*vvv
    gp = cpp*q-cp*dot-3*cross*dotp
    return k, dk, (gp*q-6*dot*g)/(q*q*q*q*speed)


def derivatives(p, samples):
    return tuple(matrix(p.shape[-2]-1, samples, i)@(p-p[..., :1, :]) for i in (1, 2, 3, 4))


def fairness(p, samples, ret, k_scale):
    """Use each projection's own length and arc-length quadrature, not parameter averages."""
    vectors = derivatives(p,samples)
    k, dk, dd = curvature(*vectors)
    return measures(vectors[0],dk,dd,ret,k_scale)


def comb_shape(dk,dd):
    """Count sign changes and independently detect a deep dip between like-signed slopes."""
    ext = changes(dk,1e-14)
    inf = changes(dd,np.maximum(1e-14,abs(dd).max(axis=-2,keepdims=True)*1e-5))
    # A genuine smooth extremum crosses zero with opposite signs on its flanks.
    # A shelf touches zero or almost zero and then recovers with the same sign.
    def flank(v):
        left = np.maximum.accumulate(v,axis=-2)
        right = np.maximum.accumulate(v[...,::-1,:],axis=-2)[...,::-1,:]
        return np.minimum(left,right)
    shoulders = np.maximum(flank(dk),flank(-dk))
    rebound = (shoulders/np.maximum(1e-14,abs(dk))).max(axis=-2)
    return dict(ext=ext,comb_inf=inf,e_terrace=np.maximum(0,inf-ext),
                slope_rebound=rebound,slope_collapse=rebound>=10.)


def measures(velocity,dk,dd,ret,k_scale):
    samples = velocity.shape[-2]
    speed = np.hypot(velocity[..., :1],velocity[..., 1:])
    weights = speed.copy()
    weights[..., [0,-1],:] *= .5
    total = weights.sum(axis=-2)
    length = total/(samples-1)
    def rms(f):
        return np.sqrt((f*f*weights).sum(axis=-2)/total)
    peak, peak2 = abs(dk).max(axis=-2), abs(dd).max(axis=-2)
    jump = abs(dd[..., -1,:]-ret)
    shape = comb_shape(dk,dd)
    ext,terrace = shape["ext"],shape["e_terrace"]
    # A monotone comb loses its shelf as the weaker acceleration lobe vanishes.
    minor = np.minimum(dd.max(axis=-2),-dd.min(axis=-2))
    mag = np.where((ext==0)&(terrace>0),length**2*np.maximum(0,minor)/k_scale,0.)
    r1,r2 = rms(dk),rms(dd)
    mean_dd = (dd*weights).sum(axis=-2)/total
    return dict(**shape, length=length, max_dkds=peak, max_d2kds2=peak2,
                d2k_new_A=dd[..., -1,:], g4_jump=jump, e_terrace_mag=mag,
                rel_dd_spread=rms(dd-mean_dd[...,None,:])*length**2/k_scale,
                rel_dk=length*r1/k_scale, rel_dk_peak=length*peak/k_scale,
                rel_d2k=length**2*r2/k_scale, rel_d2k_peak=length**2*peak2/k_scale,
                rel_g4=length**2*jump/k_scale,
                e_dk=length**2*r1, e_dk_peak=length**2*peak,
                e_d2k=length**3*r2, e_d2k_peak=length**3*peak2, e_g4=length**3*jump)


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


def describe(k, dk, dd=None):
    out = {}
    for j, name in enumerate(PLANES):
        peak = float(abs(k[:, j]).max())
        out[name] = dict(reversals=int(changes(k, 1e-12)[j]), extrema=int(changes(dk, 1e-14)[j]),
                         min_radius=1/peak if peak > 1e-15 else None, max_dkds=float(abs(dk[:, j]).max()),
                         comb=k[:, j].tolist())
        if dd is not None:
            peak2 = abs(dd[:,j]).max()
            out[name].update(max_d2kds2=float(peak2),comb_inf=int(changes(dd[:,j:j+1],max(1e-14,peak2*1e-5))[0]))
    return out


def original_comb(q):
    # Local sixth degree fits in arc fraction, shifted at each point, including both ends.
    jets = []
    for i in range(len(q)):
        start = max(0, min(i-5, len(q)-11))
        u = np.arange(start, start+11)-i
        c = np.polynomial.polynomial.polyfit(u, q[start:start+11]-q[i], 6)
        jets.append(c[1:5]*np.array([1, 2, 6, 24])[:, None])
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


def weights_ok(w):
    return ((w.min(-1) >= .10000001) &
            (w[..., 1:] <= 1.549999*w[..., :-1]).all(-1) &
            (w[..., :-1] <= 1.549999*w[..., 1:]).all(-1))


def distributions(n):
    # Radial projection onto the convex spacing polytope. Smooth monotonic and single-lobe profiles first.
    x = np.linspace(-1,1,n)
    profile = np.stack([x,-x,x**2,-x**2,np.cos(2*x),np.sin(2*x),np.sin(3*x),-np.sin(3*x)])
    rng = np.random.default_rng(943+n)
    modes = np.cos(np.pi*(np.arange(n)+.5)*np.arange(1,n)[:,None]/n)
    rows = np.vstack([profile,(rng.normal(size=(480,n-1))/np.arange(1,n)**.85)@modes])
    rows -= rows.mean(-1,keepdims=True)
    ratio = 1.549995
    limit = np.maximum.reduce([-rows.min(-1)/(1/n-.1000001),
              (rows[:,1:]-ratio*rows[:,:-1]).max(-1)*n/(ratio-1),
              (rows[:,:-1]-ratio*rows[:,1:]).max(-1)*n/(ratio-1)])
    steps = rows/limit[:,None]
    return np.concatenate([np.full((1,n),1/n), 1/n+steps,1/n+steps*rng.uniform(.1,.98,(len(steps),1))])


def control_net(w, q, jet):
    """Vectorized closed G3 elimination in the common strictly monotone X parameter."""
    n = w.shape[1]
    p = np.zeros((len(w),n+1,3))
    p[:,0],p[:,-1] = q[0],q[-1]
    p[:,1:-1,0] = q[0,0]+(q[-1,0]-q[0,0])*np.cumsum(w,axis=1)[:,:-1]
    x = p[:,-4:,0:1]
    u = n*(x[:,-1]-x[:,-2])
    v = n*(n-1)*(x[:,-1]-2*x[:,-2]+x[:,-3])
    h = n*(n-1)*(n-2)*(x[:,-1]-3*x[:,-2]+3*x[:,-3]-x[:,-4])
    a,b,c = jet
    y = p[:,:,1:]
    y[:,-2] = y[:,-1]-a*u/n
    y[:,-3] = 2*y[:,-2]-y[:,-1]+(b*u*u+a*v)/(n*(n-1))
    y[:,-4] = y[:,-1]-3*y[:,-2]+3*y[:,-3]-(c*u**3+3*b*u*v+a*h)/(n*(n-1)*(n-2))
    return p


def boundary_g4(p,jet,fourth):
    """Complete the fifth pole from A by Faà di Bruno, leaving one free pair at degree six."""
    n = p.shape[1]-1
    dx,ddx,d3x,d4x = [matrix(n,2,k)[-1]@(p[:,:,0:1]-p[:,-1:,0:1]) for k in (1,2,3,4)]
    a,b,c = jet
    val = fourth*dx**4+6*c*dx**2*ddx+b*(3*ddx**2+4*dx*d3x)+a*d4x
    y=p[:,:,1:]
    return val/(n*(n-1)*(n-2)*(n-3))-y[:,-1]+4*y[:,-2]-6*y[:,-3]+4*y[:,-4]


def fit_free(p,dense,count=61):
    n=p.shape[1]-1
    b=matrix(n,count)
    ref=dense if dense[0,0]<dense[-1,0] else dense[::-1]
    at=b@p
    residual=np.stack([np.interp(at[:,:,0],ref[:,0],col) for col in ref[:,1:].T],axis=2)-at[:,:,1:]
    return np.linalg.pinv(b[:,1:n-3])@residual


def critical_grid(p, acceleration=False):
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
        h = g.deriv()*q-3*g*q.deriv()
        # Include stationary points of acceleration to bracket even narrow reversal lobes.
        roots = (g,h,h.deriv()*q-4.5*h*q.deriv()) if acceleration else (g,h)
        for polynomial in roots:
            for root in polynomial.roots():
                if abs(root.imag) < 1e-6 and -1 < root.real < 1:
                    grid.append((1+root.real)/2)
    t = np.unique(grid)
    t = np.sort(np.r_[t, .5*(t[1:]+t[:-1])])
    return curvature(*(basis(n-i, t)@np.diff(p, i, axis=0)*math.prod(range(n-i+1, n+1))
                       for i in range(1,5 if acceleration else 4)))


def objective(maximum, rms, metrics, opt):
    """Rank feasible combs ahead of shelves within budget, keeping a fallback for tight budgets."""
    style = opt["style"]
    terrace = metrics["e_terrace"]
    by_plane = (.04*metrics["rel_dk"]+.12*metrics["rel_dk_peak"]
                +.009*(metrics["rel_d2k"]+.4*metrics["rel_d2k_peak"])
                +(.024 if style=="fair" else .020)*metrics["rel_g4"]
                +.10*np.log1p(metrics["rel_g4"])+.35*metrics["ext"]
                +.8*(-np.expm1(-metrics["rel_g4"]))
                +7.*(-np.expm1(-metrics["rel_d2k_peak"]))
                +.04*metrics["e_terrace_mag"]+.6*terrace
                +.4*(-np.expm1(-5*metrics["rel_dd_spread"])))
    # The fixed source scales do not change as the population evolves.
    regularity = {"fair":1., "balanced":.6, "tight":.004}[style]*by_plane.mean(-1)
    proximity = maximum+.012*rms
    cost = regularity+(.035 if style=="fair" else 1.)*proximity
    if style=="balanced":
        # Preserve nearly exact fits on already smooth geometry.
        cost *= .12+.88*np.minimum(proximity/.05,1.)
    # Bound the continuous score monotonically, so it cannot override the priority bands.
    score = 100*cost/(100+cost)
    if style!="tight":
        score += 200*((terrace>0)|metrics["slope_collapse"]).any(axis=-1)
    return np.where(maximum<=opt["target"],score,1000+proximity+.001*regularity)


def errors(p, dense, count):
    n = p.shape[1]-1
    at = matrix(n,count)@p
    ref = dense if dense[0,0]<dense[-1,0] else dense[::-1]
    return np.stack([np.interp(at[:,:,0],ref[:,0],col) for col in ref[:,1:].T],axis=2)-at[:,:,1:]


def evaluate(p, dense, opt, count):
    vec = derivatives(p,count)
    k, dk, dd = curvature(*vec)
    ok = valid(k,dk,opt).all(-1)
    delta = errors(p,dense,count)
    # Tangent-normal projection for the population. Final candidates use bidirectional nearest segments.
    v = vec[0]
    h = (delta*delta).sum(-1)-(delta*v[:,:,1:]).sum(-1)**2/(v*v).sum(-1)
    peak = np.sqrt(np.maximum(0,h.max(-1)))
    rms = np.sqrt(np.maximum(0,h.mean(-1)))
    terms = measures(vec[0],dk,dd,opt["ret"],opt["k_scale"])
    score = objective(peak,rms,terms,opt)
    return np.where(ok,score,1e5+peak+terms["e_d2k"].sum(-1)*.001),peak


def starts(n,q,jet,opt,dense):
    w = distributions(n)
    p = control_net(w,q,jet)
    free = slice(1,n-3)
    p[:,free,1:] = fit_free(p,dense)
    rank,dist = evaluate(p,dense,opt,41)
    # Include least-squares, regular and dispersed abscissae even when a plane is initially infeasible.
    idx = np.unique(np.r_[np.arange(9),rank.argsort()[:32],dist.argsort()[:25],np.arange(0,len(p),22)])
    p,w = p[idx],w[idx]
    if n==5:
        # Smooth geometric progressions cover gentle, nearly constant acceleration profiles.
        rows = np.exp(np.linspace(-.23,.23,61)[:,None]*np.arange(n))
        rows /= rows.sum(1,keepdims=True)
        extra = rows[weights_ok(rows)]
        nets = control_net(extra,q,jet)
        nets[:,free,1:] = fit_free(nets,dense)
        p,w = np.vstack([p,nets]),np.vstack([w,extra])
    b = matrix(n,41)[:,free]
    delta = errors(p,dense,41)
    scale = np.maximum(abs(delta).max(1),.003)[:,None,:]/b.max(0)[:,None]
    grid = [0., .07,-.07,.25,-.25,.65,-.65,1.4,-1.4,3.,-3.]
    steps = np.array(list(product(grid,repeat=n-4)))
    shifts = scale[:,None,:,:]*steps[None,:,:,None]
    # Exact fourth-order pole and best remaining ordinate in least squares.
    g4 = boundary_g4(p,jet,opt["fourth"])-p[:,n-4,1:]
    exact = np.zeros_like(scale)
    exact[:,-1] = g4
    if n==6:
        exact[:,0] = -g4*(b[:,1]@b[:,0])/(b[:,0]@b[:,0])
    shifts = np.concatenate([shifts,exact[:,None]],axis=1)
    # Independently select each plane at fixed X. Chunk to cap transient memory.
    selected = []
    for i in range(0,len(w),12):
        sub = shifts[i:i+12]
        batch = np.repeat(p[i:i+12],sub.shape[1],axis=0)
        batch[:,free,1:] += sub.reshape(-1,n-4,2)
        k,dk = comb(batch,41)
        feasible = valid(k,dk,opt).reshape(len(sub),-1,2)
        residual = delta[i:i+12,None]-b@sub
        loss = abs(residual).max(2)+.01*np.sqrt((residual**2).mean(2))
        pick = np.argmin(loss+1e5*(~feasible),axis=1)
        selected.append(sub[np.arange(len(sub))[:,None],pick,:,np.arange(2)].transpose(0,2,1))
    fitted = np.concatenate(selected)
    return np.vstack([np.column_stack([w,a.reshape(len(w),-1)]) for a in (fitted,exact,0*fitted)])


def refine(z,n,q,jet,opt,dense):
    """Elitist population in the constrained spacing simplex and residual pole coordinates."""
    rng = np.random.default_rng(904+n)
    def assess(rows,count):
        p = control_net(rows[:,:n],q,jet)
        p[:,1:n-3,1:] = fit_free(p,dense)+rows[:,n:].reshape(-1,n-4,2)
        if n==5 and opt["style"]!="tight":
            # Exact fourth-order continuation in one plane still leaves the other ordinate free.
            bound = boundary_g4(p,jet,opt["fourth"])
            variants = np.tile(p,(3,1,1))
            variants[len(p):2*len(p),1,1] = bound[:,0]
            variants[2*len(p):,1,2] = bound[:,1]
            scores,dist = evaluate(variants,dense,opt,count)
            pick = np.arange(len(p))+len(p)*scores.reshape(3,-1).argmin(0)
            return variants[pick],scores[pick],dist[pick]
        scores,dist = evaluate(p,dense,opt,count)
        return p,scores,dist
    history = []
    for iteration in range(45):
        count = 51 if iteration < 25 else 101
        p,score,dist = assess(z,count)
        ids = score.argsort()
        if score[ids[0]] >= 1e5:
            return []
        history.extend(p[ids[:2]])
        # Keep some low-deviation feasible parents, even for the smoothest strategy.
        low = np.where(score<1e5,dist,np.inf).argsort()[:5]
        elite = z[np.r_[ids[:20],low]]
        size = 112
        a,b,c = elite[rng.integers(0,len(elite),(3,size))]
        a[:24] = elite[0]
        trial = a+.64*(b-c)
        scale = .82**(iteration//2)
        trial[:72] = a[:72]
        jitter = rng.normal(size=trial.shape)
        jitter[:, :n] -= jitter[:, :n].mean(1,keepdims=True)
        jitter[:, :n] *= .022*scale
        jitter[:, n:] *= max(.006,min(2.,dist[ids[0]]))*scale
        jitter[24:43,:n] = 0
        jitter[43:66,n:] = 0
        trial[:72] += jitter[:72]
        # Intersect a -> trial with every linear inequality. Preserve the sum exactly.
        def margins(r):
            x = r[:,:n]
            return np.hstack([x-.10000005,1.549998*x[:,1:]-x[:,:-1],1.549998*x[:,:-1]-x[:,1:]])
        start, end = margins(a), margins(trial)
        factor = np.min(np.where(end<0,start/np.maximum(start-end,1e-16),1.),axis=1)
        trial = a+factor[:,None]*(trial-a)
        trial[:,n-1] = 1-trial[:,:n-1].sum(1)
        z = np.vstack([elite,trial[weights_ok(trial[:,:n])]])
    # Adapt joint directions to narrow feasible valleys (budget, rate and spacing can be active together).
    if score[ids[0]]<1e5:
        center = elite[0].copy()
        step = np.r_[np.full(n,.007),np.full(2*(n-4),max(.002,min(.35,dist[ids[0]]*.32)))]
        cov = np.diag(step**2)
        path = np.zeros_like(step)
        for it in range(52):
            noise = rng.multivariate_normal(path*.55,cov,size=63,method="eigh")
            noise[:,:n] -= noise[:,:n].mean(1,keepdims=True)
            trial = center+noise
            a0,b0 = margins(center[None]),margins(trial)
            frac = np.where(b0<0,a0/np.maximum(a0-b0,1e-16),1.).min(1)
            trial = center+frac[:,None]*noise
            trial[:,n-1] = 1-trial[:,:n-1].sum(1)
            trial = np.vstack([center,trial[weights_ok(trial[:,:n])]])
            p,cost,_ = assess(trial,81)
            ids = cost.argsort()
            history.append(p[ids[0]])
            # Exclude stalled steps on active faces when estimating covariance.
            moves = trial[ids]-center
            usable = moves[np.linalg.norm(moves/step,axis=1)>1e-5][:10]
            if len(usable)<3:
                break
            path = .65*path+1.4*moves[0]
            center = trial[ids[0]]
            cov = .79*cov+.16*(usable.T@usable/len(usable))+.05*np.outer(path,path)
    return np.asarray(history)


def solve_degree(n, q, jet, opt, dense):
    # A small search reserve covers fine rediscretization near an active budget.
    search = dict(opt,target=opt["target"]-min(.004,.005*opt["target"]))
    seeds = starts(n,q,jet,search,dense)
    if n==6 and "lower" in opt:
        low = opt["lower"]
        alpha = np.arange(1,6)[:,None]/6
        up = np.vstack([low[0],alpha*low[:-1]+(1-alpha)*low[1:],low[-1]])
        w = np.diff(up[:,0])/(q[-1,0]-q[0,0])
        # Lift a feasible quintic where its degree-elevated spacings also satisfy the new bounds.
        if weights_ok(w):
            fit = fit_free(control_net(w[None],q,jet),dense)[0]
            seeds = np.vstack([seeds,np.r_[w,(up[1:3,1:]-fit).ravel()]])
    pool = refine(seeds,n,q,jet,search,dense)
    if not len(pool):
        return
    pool = np.unique(pool,axis=0)
    rank,_ = evaluate(pool,dense,opt,401)
    choices = []
    for i in rank.argsort():
        p = pool[i]
        if rank[i]>=1e5:
            break
        k,dk,dd = critical_grid(p,acceleration=True)
        if not valid(k,dk,opt).all():
            continue
        dev = deviation(dense, matrix(n,len(dense))@p)
        terms = fairness(p,1001,opt["ret"],opt["k_scale"])
        terms.update(comb_shape(dk,dd))
        cost = float(objective(dev["max_mm"],dev["rms_mm"],terms,opt))
        choices.append((cost,p,dev))
        if len(choices)>=5 and min(x[0] for x in choices)<100:
            break
        if len(choices)>=10 and rank[i]>=1000:
            break
    if choices:
        return min(choices,key=lambda x:x[0])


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


def retained_comb(tail,jet,span):
    # Chord-length neighborhoods handle the nonuniform, near-A sampling.
    arc = np.r_[0.,np.cumsum(np.linalg.norm(np.diff(tail,axis=0),axis=1))]
    k = []
    for i,s in enumerate(arc):
        pick = np.argsort(abs(arc-s))[:17]
        u = arc[pick]-s
        scale = max(abs(u))
        c = np.polynomial.polynomial.polyfit(u/scale,tail[pick]-tail[i],5)
        k.append(curvature(c[1],2*c[2],6*c[3])[0])
    k[0] = np.sign(span)*jet[1]/(1+jet[0]**2)**1.5
    return dict(progress=(1+np.r_[0.,np.cumsum(abs(np.diff(tail[:,0])))]/abs(span)).tolist(),length_mm=float(arc[-1]),
                **{name:np.array(k)[:,i].tolist() for i,name in enumerate(PLANES)})


def _solve_default(q, tail, radius=(250, 250), max_dkds=None, target=1., extrema=1, degree=0,
          output_extrapol=False, extension=100., style="balanced"):
    require(style in ("balanced","fair","tight"), "请选择有效光顺策略")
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
    original = original_comb(q)
    k_scale = np.maximum(np.maximum(abs(original[0]).max(axis=0),abs(k)),1e-6)
    opt = dict(k_scale=k_scale,radius=np.array(radius), rate=max_dkds if max_dkds is not None else np.inf,
               extrema=extrema, sign=sign, style=style, target=target,
               ret=np.array(fit["d2k_ret_A"]), fourth=np.array(fit["fourth"]))
    dense = resample(q, 1601)
    require(np.min(s*np.diff(dense[:, 0])) > 0, "待调段 X 方向存在折返")
    candidates = {}
    for n in ([degree] if degree else [5, 6]):
        result = solve_degree(n, q, jet, opt, dense)
        if result:
            candidates[n] = result
            if n==5:
                opt["lower"] = result[1]
    require(candidates, "未找到满足硬约束的解，请检查点 A 保留侧曲率、变化率及主弯方向，尝试移动点 A")
    costs = {n: dev["max_mm"] for n, (_,p,dev) in candidates.items()}
    scores = {n: cost for n,(cost,p,dev) in candidates.items()}
    def selection_key(n):
        score = scores[n]
        if n==6 and style!="tight" and costs[n]<=target:
            score = 1.025*score+.005
        return (costs[n]>target,score)
    n = min(scores,key=selection_key)
    _, p, dev = candidates[n]
    weights = np.diff(p[:,0])/(p[-1,0]-p[0,0])
    ratio = weights[1:]/weights[:-1]
    require(weights_ok(weights), "控制点间距超限")
    metrics = fairness(p,1001,opt["ret"],opt["k_scale"])
    _,dk,dd = critical_grid(p,acceleration=True)
    metrics.update(comb_shape(dk,dd))
    clean = not bool(np.any((metrics["e_terrace"]>0)|metrics["slope_collapse"]))
    excess = dev['max_mm'] > target
    plane = "XY" if dev["y_mm"] > dev["z_mm"] else "ZX"
    before = describe(*original)
    after = describe(*comb(p, 401))
    # Plot the two combs against the same absolute-X progress, independent of pole spacing.
    xx = matrix(n, 401)@p[:, 0]
    for i,name in enumerate(PLANES):
        after[name].update({key:val[i].item() for key,val in metrics.items()})
        after[name]["extrema"] = after[name]["ext"]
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
                zero_terrace=clean, best_by_degree=costs, k_scale=k_scale.tolist(), scores=scores, style=style, weights=weights.tolist(),
                min_weight=float(weights.min()), max_ratio=float(np.maximum(ratio,1/ratio).max()),
                retained_comb=retained_comb(tail,jet,(q[-1,0]-q[0,0])), exceeds_target_dev=bool(excess), bottleneck=reason,
                seconds=time.perf_counter()-start, sign=sign.tolist(), target=target,
                radius=list(radius), max_dkds=max_dkds, extrema=extrema,
                extension=extension if output_extrapol else 0)


def _min_deviation_solver():
    """Unmodified solver functions from a07cf61. Shared helpers are identical in v0.3 and v0.4."""
    def fairness(p, samples, ret):
        """Use each projection's own length and arc-length quadrature, not parameter averages."""
        vectors = derivatives(p,samples)
        k, dk, dd = curvature(*vectors)
        return measures(vectors[0],dk,dd,ret)

    def measures(velocity,dk,dd,ret):
        samples = velocity.shape[-2]
        speed = np.hypot(velocity[..., :1],velocity[..., 1:])
        weights = speed.copy()
        weights[..., [0,-1],:] *= .5
        total = weights.sum(axis=-2)
        length = total/(samples-1)
        def rms(f):
            return np.sqrt((f*f*weights).sum(axis=-2)/total)
        peak, peak2 = abs(dk).max(axis=-2), abs(dd).max(axis=-2)
        jump = abs(dd[..., -1,:]-ret)
        inf = changes(dd, np.maximum(1e-14, peak2[...,None,:]*1e-6))
        return dict(length=length, comb_inf=inf, max_dkds=peak, max_d2kds2=peak2,
                    d2k_new_A=dd[..., -1,:], g4_jump=jump,
                    e_dk=length**2*rms(dk), e_dk_peak=length**2*peak,
                    e_d2k=length**3*rms(dd), e_d2k_peak=length**3*peak2,
                    e_g4=length**3*jump, e_cinf=np.maximum(0,inf-1))

    def describe(k, dk, dd=None):
        out = {}
        for j, name in enumerate(PLANES):
            peak = float(abs(k[:, j]).max())
            out[name] = dict(reversals=int(changes(k, 1e-12)[j]), extrema=int(changes(dk, 1e-14)[j]),
                             min_radius=1/peak if peak > 1e-15 else None, max_dkds=float(abs(dk[:, j]).max()),
                             comb=k[:, j].tolist())
            if dd is not None:
                peak2 = abs(dd[:,j]).max()
                out[name].update(max_d2kds2=float(peak2),comb_inf=int(changes(dd[:,j:j+1],max(1e-14,peak2*1e-6))[0]))
        return out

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

    def objective(maximum, rms, metrics, opt):
        # Projected arc lengths nondimensionalize all derivatives. One score unit is one mm of deviation.
        style = opt["style"]
        smooth = (.09*metrics["e_dk"]+.27*metrics["e_dk_peak"]
                  +.018*(metrics["e_d2k"]+.4*metrics["e_d2k_peak"])
                  +(.045 if style == "fair" else .009)*metrics["e_g4"]
                  +.95*metrics["e_cinf"]).sum(-1)
        proximity = maximum+.012*rms
        regularity = {"fair":1., "balanced":.45, "tight":.006}[style]*smooth
        cost = regularity+(.035 if style == "fair" else 1.)*proximity
        return np.where(maximum <= opt["target"], cost,
                        1000+proximity+.001*regularity)

    def evaluate(p, dense, opt, count):
        vec = derivatives(p,count)
        k, dk, dd = curvature(*vec)
        ok = valid(k,dk,opt).all(-1)
        delta = errors(p,dense,count)
        # Tangent-normal projection for the population. Final candidates use bidirectional nearest segments.
        v = vec[0]
        h = (delta*delta).sum(-1)-(delta*v[:,:,1:]).sum(-1)**2/(v*v).sum(-1)
        peak = np.sqrt(np.maximum(0,h.max(-1)))
        rms = np.sqrt(np.maximum(0,h.mean(-1)))
        terms = measures(vec[0],dk,dd,opt["ret"])
        score = objective(peak,rms,terms,opt)
        return np.where(ok,score,1e5+peak+terms["e_d2k"].sum(-1)*.001),peak

    def starts(n,q,jet,opt,dense):
        w = distributions(n)
        p = control_net(w,q,jet)
        free = slice(1,n-3)
        p[:,free,1:] = fit_free(p,dense)
        rank,dist = evaluate(p,dense,opt,41)
        # Include least-squares, regular and dispersed abscissae even when a plane is initially infeasible.
        idx = np.unique(np.r_[np.arange(9),rank.argsort()[:32],dist.argsort()[:25],np.arange(0,len(p),22)])
        p,w = p[idx],w[idx]
        b = matrix(n,41)[:,free]
        delta = errors(p,dense,41)
        scale = np.maximum(abs(delta).max(1),.003)[:,None,:]/b.max(0)[:,None]
        grid = [0., .07,-.07,.25,-.25,.65,-.65,1.4,-1.4,3.,-3.]
        steps = np.array(list(product(grid,repeat=n-4)))
        shifts = scale[:,None,:,:]*steps[None,:,:,None]
        # Exact fourth-order pole and best remaining ordinate in least squares.
        g4 = boundary_g4(p,jet,opt["fourth"])-p[:,n-4,1:]
        exact = np.zeros_like(scale)
        exact[:,-1] = g4
        if n==6:
            exact[:,0] = -g4*(b[:,1]@b[:,0])/(b[:,0]@b[:,0])
        shifts = np.concatenate([shifts,exact[:,None]],axis=1)
        # Independently select each plane at fixed X. Chunk to cap transient memory.
        selected = []
        for i in range(0,len(w),12):
            sub = shifts[i:i+12]
            batch = np.repeat(p[i:i+12],sub.shape[1],axis=0)
            batch[:,free,1:] += sub.reshape(-1,n-4,2)
            k,dk = comb(batch,41)
            feasible = valid(k,dk,opt).reshape(len(sub),-1,2)
            residual = delta[i:i+12,None]-b@sub
            loss = abs(residual).max(2)+.01*np.sqrt((residual**2).mean(2))
            pick = np.argmin(loss+1e5*(~feasible),axis=1)
            selected.append(sub[np.arange(len(sub))[:,None],pick,:,np.arange(2)].transpose(0,2,1))
        fitted = np.concatenate(selected)
        return np.vstack([np.column_stack([w,a.reshape(len(w),-1)]) for a in (fitted,exact,0*fitted)])

    def refine(z,n,q,jet,opt,dense):
        """Elitist population in the constrained spacing simplex and residual pole coordinates."""
        rng = np.random.default_rng(904+n)
        def unpack(rows):
            p = control_net(rows[:,:n],q,jet)
            p[:,1:n-3,1:] = fit_free(p,dense)+rows[:,n:].reshape(-1,n-4,2)
            return p
        history = []
        for iteration in range(45):
            count = 51 if iteration < 25 else 101
            p = unpack(z)
            score,dist = evaluate(p,dense,opt,count)
            ids = score.argsort()
            if score[ids[0]] >= 1e5:
                return []
            history.extend(p[ids[:2]])
            # Keep some low-deviation feasible parents, even for the smoothest strategy.
            low = np.where(score<1e5,dist,np.inf).argsort()[:5]
            elite = z[np.r_[ids[:20],low]]
            size = 112
            a,b,c = elite[rng.integers(0,len(elite),(3,size))]
            a[:24] = elite[0]
            trial = a+.64*(b-c)
            scale = .82**(iteration//2)
            trial[:72] = a[:72]
            jitter = rng.normal(size=trial.shape)
            jitter[:, :n] -= jitter[:, :n].mean(1,keepdims=True)
            jitter[:, :n] *= .022*scale
            jitter[:, n:] *= max(.006,min(2.,dist[ids[0]]))*scale
            jitter[24:43,:n] = 0
            jitter[43:66,n:] = 0
            trial[:72] += jitter[:72]
            # Intersect a -> trial with every linear inequality. Preserve the sum exactly.
            def margins(r):
                x = r[:,:n]
                return np.hstack([x-.10000005,1.549998*x[:,1:]-x[:,:-1],1.549998*x[:,:-1]-x[:,1:]])
            start, end = margins(a), margins(trial)
            factor = np.min(np.where(end<0,start/np.maximum(start-end,1e-16),1.),axis=1)
            trial = a+factor[:,None]*(trial-a)
            trial[:,n-1] = 1-trial[:,:n-1].sum(1)
            z = np.vstack([elite,trial[weights_ok(trial[:,:n])]])
        # Adapt joint directions to narrow feasible valleys (budget, rate and spacing can be active together).
        if score[ids[0]]<1e5:
            center = elite[0].copy()
            step = np.r_[np.full(n,.007),np.full(2*(n-4),max(.002,min(.35,dist[ids[0]]*.32)))]
            cov = np.diag(step**2)
            path = np.zeros_like(step)
            for it in range(52):
                noise = rng.multivariate_normal(path*.55,cov,size=63,method="eigh")
                noise[:,:n] -= noise[:,:n].mean(1,keepdims=True)
                trial = center+noise
                a0,b0 = margins(center[None]),margins(trial)
                frac = np.where(b0<0,a0/np.maximum(a0-b0,1e-16),1.).min(1)
                trial = center+frac[:,None]*noise
                trial[:,n-1] = 1-trial[:,:n-1].sum(1)
                trial = np.vstack([center,trial[weights_ok(trial[:,:n])]])
                p = unpack(trial)
                cost,_ = evaluate(p,dense,opt,81)
                ids = cost.argsort()
                history.append(p[ids[0]])
                # Exclude stalled steps on active faces when estimating covariance.
                moves = trial[ids]-center
                usable = moves[np.linalg.norm(moves/step,axis=1)>1e-5][:10]
                if len(usable)<3:
                    break
                path = .65*path+1.4*moves[0]
                center = trial[ids[0]]
                cov = .79*cov+.16*(usable.T@usable/len(usable))+.05*np.outer(path,path)
        return np.asarray(history)

    def solve_degree(n, q, jet, opt, dense):
        # A small search reserve covers fine rediscretization near an active budget.
        search = dict(opt,target=opt["target"]-min(.004,.005*opt["target"]))
        seeds = starts(n,q,jet,search,dense)
        if n==6 and "lower" in opt:
            low = opt["lower"]
            alpha = np.arange(1,6)[:,None]/6
            up = np.vstack([low[0],alpha*low[:-1]+(1-alpha)*low[1:],low[-1]])
            w = np.diff(up[:,0])/(q[-1,0]-q[0,0])
            # Lift a feasible quintic where its degree-elevated spacings also satisfy the new bounds.
            if weights_ok(w):
                fit = fit_free(control_net(w[None],q,jet),dense)[0]
                seeds = np.vstack([seeds,np.r_[w,(up[1:3,1:]-fit).ravel()]])
        pool = refine(seeds,n,q,jet,search,dense)
        if not len(pool):
            return
        pool = np.unique(pool,axis=0)
        rank,_ = evaluate(pool,dense,opt,401)
        choices = []
        for i in rank.argsort():
            p = pool[i]
            if rank[i]>=1e5 or not valid(*critical_grid(p), opt).all():
                continue
            dev = deviation(dense, matrix(n,len(dense))@p)
            terms = fairness(p,1001,opt["ret"])
            cost = float(objective(dev["max_mm"],dev["rms_mm"],terms,opt))
            choices.append((cost,p,dev))
            if len(choices)>=5 and min(x[0] for x in choices)<1000:
                break
            if len(choices)>=10 and rank[i]>=1000:
                break
        if choices:
            return min(choices,key=lambda x:x[0])

    def solve(q, tail, radius=(250, 250), max_dkds=None, target=1., extrema=1, degree=0,
              output_extrapol=False, extension=100., style="balanced"):
        require(style in ("balanced","fair","tight"), "请选择有效光顺策略")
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
                   extrema=extrema, sign=sign, style=style, target=target,
                   ret=np.array(fit["d2k_ret_A"]), fourth=np.array(fit["fourth"]))
        dense = resample(q, 1601)
        require(np.min(s*np.diff(dense[:, 0])) > 0, "待调段 X 方向存在折返")
        candidates = {}
        for n in ([degree] if degree else [5, 6]):
            result = solve_degree(n, q, jet, opt, dense)
            if result:
                candidates[n] = result
                if n==5:
                    opt["lower"] = result[1]
        require(candidates, "未找到满足硬约束的解，请检查点 A 保留侧曲率、变化率及主弯方向，尝试移动点 A")
        costs = {n: dev["max_mm"] for n, (_,p,dev) in candidates.items()}
        scores = {n: cost for n,(cost,p,dev) in candidates.items()}
        n = min(scores, key=lambda n: (costs[n]>target, scores[n]+(.005 if n==6 else 0)))
        _, p, dev = candidates[n]
        weights = np.diff(p[:,0])/(p[-1,0]-p[0,0])
        ratio = weights[1:]/weights[:-1]
        require(weights_ok(weights), "控制点间距超限")
        metrics = fairness(p,1001,opt["ret"])
        excess = dev['max_mm'] > target
        plane = "XY" if dev["y_mm"] > dev["z_mm"] else "ZX"
        before = describe(*original_comb(q))
        after = describe(*comb(p, 401))
        # Plot the two combs against the same absolute-X progress, independent of pole spacing.
        xx = matrix(n, 401)@p[:, 0]
        for i,name in enumerate(PLANES):
            after[name].update({key:val[i].item() for key,val in metrics.items()})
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
                    best_by_degree=costs, scores=scores, style=style, weights=weights.tolist(),
                    min_weight=float(weights.min()), max_ratio=float(np.maximum(ratio,1/ratio).max()),
                    retained_comb=retained_comb(tail,jet,(q[-1,0]-q[0,0])), exceeds_target_dev=bool(excess), bottleneck=reason,
                    seconds=time.perf_counter()-start, sign=sign.tolist(), target=target,
                    radius=list(radius), max_dkds=max_dkds, extrema=extrema,
                    extension=extension if output_extrapol else 0)

    return solve


_solve_min_deviation = _min_deviation_solver()


def solve(q, tail, radius=(250, 250), max_dkds=None, target=1., extrema=1, degree=0,
          output_extrapol=False, extension=100., style="balanced", profile="default"):
    require(profile in PROFILES, "不支持的 F94 求解配置")
    solver = _solve_min_deviation if profile=="min-deviation" else _solve_default
    report = solver(q, tail, radius, max_dkds, target, extrema, degree, output_extrapol, extension, style)
    report.update(profile=profile, kernel="v0.3" if profile=="min-deviation" else "v0.4")
    return report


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
        self.profile = args.profile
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
        require(report["profile"]==self.profile, "预览配置已变更，请重新计算")
        require(not report["exceeds_target_dev"], report["bottleneck"])
        require(self.call("Sample") == self.source, "预览后输入曲线发生变化，请重新运行宏")
        with tempfile.TemporaryDirectory(prefix="F94_wire_") as directory:
            path = Path(directory)/"F94.stp"
            step(path, report['poles'])
            args = (str(path),float(report["extension"]))
            if self.profile=="min-deviation":
                reply = self.call("WriteResultTagged",*args,"F94_MinDeviation")
            else:
                reply = self.call("WriteResult",*args)
            values = reply.split("|")
            report["catia"] = dict(zip(("index", "blue", "kept", "join", "endpoint", "G0"), map(float, values)))


def format_radius(v):
    return "∞" if v is None else f"{v:.2f}"


def panel(job):
    import tkinter as tk
    from tkinter import ttk, messagebox
    root = tk.Tk()
    root.withdraw()
    profile = getattr(job,"profile","default")
    root.title(TITLES[profile])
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
    degree = combo(8, ["自动（综合偏差与光顺度）", "固定 5 阶", "固定 6 阶"])
    ttk.Checkbutton(form, text="额外输出端部曲率延伸检查线", variable=extend).grid(row=9, columnspan=2, sticky="w")
    length, lenbox = entry(10, "延伸长度 (mm)", "100")
    ttk.Label(form, text="光顺策略").grid(row=11, columnspan=2, sticky="w", pady=(10,0))
    strategy = combo(12, ["均衡光顺", "容差内最顺 · G4 过渡优先", "偏差最小优先"])
    out = tk.StringVar(value="设置参数后点击「计算预览」。")
    ttk.Label(results, textvariable=out, justify="left", width=72).pack(anchor="w")
    graph = tk.Canvas(results, width=530, height=235, background="white", highlightthickness=0)
    graph.pack(pady=(10, 0))
    status = tk.Label(main, foreground="#285577", wraplength=770, anchor="w", justify="left")
    status.grid(row=1, column=0, columnspan=2, sticky="ew", pady=6)
    actions = ttk.Frame(main)
    actions.grid(row=2, columnspan=2, sticky="e")
    current = {}
    pending = None
    def reset(*_):
        nonlocal pending
        if pending is not None:
            root.after_cancel(pending)
            pending = None
        current.clear()
        zxbox.configure(state="normal" if separate.get() else "disabled")
        lenbox.configure(state="normal" if extend.get() else "disabled")
        write.configure(state="disabled")
        graph.delete("all")
        out.set("设置参数后点击「计算预览」。")
        status.configure(text="预览不改模。红色为原线，蓝色为单段候选线。", fg="#285577")
    def schedule(*_):
        nonlocal pending
        reset()
        if dev.get().strip():
            pending = root.after(420, preview)

    def preview():
        reset()
        try:
            status.configure(text="正在搜索可行解并复核曲率…")
            root.update_idletasks()
            r = solve(job.q, job.tail, (float(xy.get()), float(zx.get() if separate.get() else xy.get())),
                      float(rate.get()) if rate.get().strip() else None, float(dev.get()), 1-mode.current(),
                      [0,5,6][degree.current()], extend.get(), float(length.get()) if extend.get() else 100.,
                      ("balanced","fair","tight")[strategy.current()],profile=profile)
            d, g = r["deviation"], r["continuity"]
            lines = [f"{r['degree']} 阶  ·  1 段     双向法向偏差 (mm)     原线基准 0 → 候选值",
                     f"最大 {d['max_mm']:.5f}    RMS {d['rms_mm']:.5f}    Y {d['y_mm']:.5f}    Z {d['z_mm']:.5f}",
                     f"端点 G0 {g['endpoint']:.1e}    A 点 G0 {g['G0']:.1e}    G1 {g['G1_deg']:.2e}°",
                     f"拟合基准 G2 最大差 {max(g['G2_abs']):.2e}    G3 最大差 {max(g['G3_abs']):.2e}"]
            for j, name in enumerate(PLANES):
                a, b = (r[key][name] for key in ('before', 'after'))
                lines += [f"{name}    反弯 {a['reversals']} → {b['reversals']}    极值 {a['extrema']} → {b['extrema']}    Rmin {format_radius(a['min_radius'])} → {format_radius(b['min_radius'])}",
                          f"峰值 |dκ/ds|   {a['max_dkds']:.3e} → {b['max_dkds']:.3e}    改善 {b['rate_gain']:.2f} 倍"]
                lines += [f"曲率梳拐折 {a['comb_inf']} → {b['comb_inf']}    峰值 |d²κ/ds²| {a['max_d2kds2']:.2e} → {b['max_d2kds2']:.2e}",
                          (f"点 A 曲率加速度跳变 {b['g4_jump']:.3e} mm⁻³" if profile=="min-deviation" else
                           f"点 A 跳变 {b['g4_jump']:.3e} mm⁻³    多余拐折 {b['e_terrace']}    斜率塌陷 {'有' if b['slope_collapse'] else '无'}")]
                origin = 62+117*j
                tail = r["retained_comb"]
                width = 470/tail["progress"][-1]
                graph.create_line(45,origin,515,origin,fill="#bccad5")
                graph.create_text(23,origin,text=name)
                scale = 43/max(1e-15,max(abs(x) for x in a["comb"]+b["comb"]+tail[name]))
                for obj,color in ((a,"#ce4747"), (b,"#0070ff"),
                                  (dict(progress=tail["progress"],comb=tail[name]),"#128554")):
                    points = [(45+width*x, origin-k*scale) for x,k in zip(obj["progress"],obj["comb"])]
                    for x,y in points[::max(1,len(points)//40)]:
                        graph.create_line(x,origin,x,y,fill=color)
                    graph.create_line(*points,fill=color,width=2)
                graph.create_line(45+width,origin-45,45+width,origin+46,fill="#3e5066",dash=(4,3))
                graph.create_text(45+width,origin-53,text="点 A",fill="#304868")
            out.set("\n".join(lines))
            current.update(r)
            if r['exceeds_target_dev']:
                status.configure(text=r["bottleneck"], fg="#ba2714")
            else:
                if profile=="min-deviation":
                    status.configure(text="通过硬约束与偏差检查。红色为原线，蓝色为候选线，绿色为保留段。写入后请自行保存。", fg="#176443")
                elif r["zero_terrace"]:
                    status.configure(text="通过约束与零平台检查。红色为原线，蓝色为候选线，绿色为保留段。写入后请自行保存。", fg="#176443")
                else:
                    status.configure(text="满足偏差及硬约束，仍有多余拐折或斜率塌陷。请核对曲率梳，可切换策略、放宽偏差或移动点 A。", fg="#985100")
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
        if var is not dev:
            var.trace_add("write", reset)
    dev.trace_add("write", schedule)
    strategy.bind("<<ComboboxSelected>>", schedule)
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
    parser.add_argument("--profile", choices=PROFILES, default="default")
    parser.add_argument("--bridge-dir", type=Path, default=home)
    parser.add_argument("--session", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--radius", nargs="+", type=float, default=[250.])
    parser.add_argument("--style", choices=("balanced","fair","tight"), default="balanced")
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
            r = dict(version=VERSION, profiles=list(PROFILES), frozen=frozen, engine=sys.executable, numpy=np.__version__,
                     tcl=tkinter.Tcl().eval('info patchlevel'), bridge=str(args.bridge_dir/BRIDGE))
            require(np.allclose(matrix(6, 401).sum(axis=1), 1), "Bernstein 自检失败")
            win32com.client.Dispatch("Scripting.Dictionary")
        else:
            job = Job(args)
            if args.from_catia:
                panel(job)
                return 0
            r = solve(job.q, job.tail, args.radius*2 if len(args.radius)==1 else args.radius,
                      args.max_dkds, args.target, args.extrema, args.degree, args.output_extrapol, args.extension, args.style, profile=args.profile)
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


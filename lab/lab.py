"""一次性研究：建議買進名單裡，哪些條件真的有加分（不發布、不存快取）"""
import sys, os, json
sys.path.insert(0, "scripts")
import numpy as np, build_lowbase as bl, build_adjust, backtest as bt
h = bl.load_hist()
ev = json.load(__import__("gzip").open("cache/exr.json.gz", "rt"))["ev"]
ser = bl.adj_series(h, ev); dates = sorted(h["days"])
cap = {}
fm = bt.fit_model
def fit(F, *a, **k):
    cap["F"] = F; return fm(F, *a, **k)
bt.fit_model = fit
bt.gran_study = bt.momentum_plan = lambda *a, **k: None
def pv(sim, summ, X):
    cap["X"] = X; cap["sim"] = {p: sim(*p, None, full=True) for p in ((1.5, 0), (2.0, 0), (3.0, 0))}
    raise RuntimeError("stop")
bt.plan_validate = pv
try: bt.run(ser, dates)
except Exception as e: print("run end", e)
X, F = cap["X"], cap["F"]; si, sj, rank, br, inl = (X[k] for k in ("si", "sj", "rank", "br", "inlist")); N = len(dates)
b = np.where(np.isnan(X["breadth"]), 50, X["breadth"]); mn = np.array([b[max(0, i - 9):i + 1].min() for i in range(N)])
code = np.array([bt.light_state(b[i], mn[i]) for i in range(N)]); go = np.isin(code, ["green2", "green", "rebound"])
C = X["Cv"]; cols = list(F["ch"].columns); O = X["Ow"]
ret, kind, days, ix = cap["sim"][(1.5, 0)]
m = go[si[ix]] & inl[ix] & ~np.isnan(ret); K = ix[m]; R = (ret[m] - bt.SLIP) * 100; I, J = si[K], sj[K]; yr = np.array([int(dates[i][:4]) for i in I])
g = lambda k: F[k].values[I, J]
um, inv = np.unique(I, return_inverse=True); dm = np.bincount(inv, R) / np.bincount(inv); Xs = R - dm[inv]     # 扣掉同一天名單平均
print("Q 樣本", len(R), "日", len(um), "平均 %.2f 勝率 %.1f" % (R.mean(), (R > 0).mean() * 100))
def tst(nm, c):
    c = np.asarray(c, bool); o = []
    for w in (np.ones(len(R), bool), yr < 2018, yr >= 2018):
        k = c & w
        if k.sum() < 100: o.append("  --  "); continue
        # 以「波段（每 20 個訊號日一組）」聚類
        dsum = np.bincount(inv[k], Xs[k], len(um)); dn = np.bincount(inv[k], minlength=len(um)); u = np.flatnonzero(dn); grp = um[u] // 20
        gs = np.unique(grp); v = np.array([dsum[u[grp == q]].sum() for q in gs]); mu = Xs[k].mean()
        nn = np.array([dn[u[grp == q]].sum() for q in gs]); se = np.sqrt(((v - mu * nn) ** 2).sum()) / nn.sum()
        o.append("%+.2f(t%+.1f)" % (mu, mu / se if se else 0))
    print("Q %-26s n%6d 絕對%+5.2f 勝%4.1f｜相對同日 全%s 前%s 後%s" % (nm, c.sum(), R[c].mean(), (R[c] > 0).mean() * 100, *o), flush=True)
rk = rank[K]
for a_, b_ in ((0, 1), (0, 3), (3, 6), (6, 12)): tst(f"排名 {a_}-{b_}%", (rk >= a_) & (rk < b_))
amt = g("amt")
for a_, b_ in ((.2, .5), (.5, 1), (1, 3), (3, 10), (10, 1e9)): tst(f"成交額 {a_}-{b_}億", (amt >= a_) & (amt < b_))
rv = g("rvy")
for a_, b_ in ((-101, -20), (-20, 0), (0, 20), (20, 50), (50, 999)): tst(f"營收年增 {a_}~{b_}", (rv >= a_) & (rv < b_))
for k_, bs in (("f20p", (-99, -5, 0, 5, 99)), ("t20p", (-99, -.5, .001, 3, 99)), ("f5p", (-99, -8, 0, 8, 99)), ("mb20", (-101, -20, -10, 0, 10, 999)), ("mu", (-1, 5, 15, 30, 101)), ("d60", (-99, -30, -20, -12, -5, 5)), ("vol20", (0, 2, 3, 4, 5, 99)), ("ch", (-10, -3, 0, 3, 7, 11)), ("r5", (-99, -10, -3, 3, 10, 99)), ("vr", (0, .6, 1, 1.6, 99)), ("pos", (-1, 5, 15, 30, 61)), ("dd", (-99, -55, -45, -35, -25, 0))):
    x = g(k_)
    for a_, b_ in zip(bs, bs[1:]): tst(f"{k_} {a_}~{b_}", (x >= a_) & (x < b_))
px = C[I, J]
S = set(zip(I[...].tolist(), J.tolist())); rep = np.array([(i - 1, j) in S and (i - 2, j) in S for i, j in zip(I, J)]); tst("連續 3 天在榜", rep); tst("新進榜", np.array([(i - 1, j) not in S for i, j in zip(I, J)]))
np.savez_compressed("lab_out.npz", si=si, sj=sj, rank=rank, inl=inl, breadth=X["breadth"], C=C.astype("f4"), cols=np.array(cols), dates=np.array(dates), o0=X["Ow"][:, 0], px=X["px"],
    core=np.array(bt.CORE), **{f"{n}_{int(p[0]*10)}": v for p, t in cap["sim"].items() for n, v in zip(("ret", "kind", "days", "ix"), t)}, **{"f_" + k: F[k].values[si, sj].astype("f4") for k in F})

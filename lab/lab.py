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

f5, d60, dd, mu, rv = (g(k) for k in ("f5p", "d60", "dd", "mu", "rvy")); rk = rank[K]
FL = {"外資5日大買": f5 > 8, "離季線近": d60 > -12, "跌不夠深": dd > -35, "融資使用率<5": mu < 5}
BO = rv >= 20
E = C.shape[0]; ent = O[K, 0]; D = days[m]; RR = ret[m]
def port(keep, key=None, t0=None, t1=None, idle=True, M=10):
    k = keep & (yr >= (t0 or 0)) & (yr < (t1 or 9999)); key = rk if key is None else key
    tr = [(int(I[q] + 1), int(I[q] + D[q]), float(RR[q]), int(J[q]), float(key[q]), float(ent[q])) for q in np.flatnonzero(k)]
    return bt.portfolio_sim(tr, C, dates, M, idle=bt.CORE if idle else None, slip=bt.SLIP)
def line(nm, keep, key=None):
    o = []
    for w in (yr > 0, yr < 2018, yr >= 2018):
        k = keep & w; o.append("%5d筆 %+.2f 勝%.1f" % (k.sum(), R[k].mean(), (R[k] > 0).mean() * 100))
    p = [port(keep, key), port(keep, key, 0, 2018, False), port(keep, key, 2018, None, False), port(keep, key, idle=False), port(keep, key, idle=False, M=5)]
    print("Q %-22s %s｜配0050 %s｜單獨前 %s｜單獨後 %s｜單獨 %s｜5檔 %s" % (nm, " / ".join(o), *["%s%%/%s" % (x.get("cagr"), x.get("mdd")) for x in p]), flush=True)
    return p
al = np.ones(len(R), bool); A2 = FL["外資5日大買"] | FL["離季線近"]
line("現在", al); line("剔兩項", ~A2)
for z in (4, 6, 10, 12): line(f"外資門檻{z}", ~((f5 > z) | FL["離季線近"]))
for z in (-9, -15, -18): line(f"季線門檻{z}", ~(FL["外資5日大買"] | (d60 > z)))
c_ = code[I]
for st_n in ("green2", "green", "rebound"):
    q = c_ == st_n; print("Q 燈號", st_n, "現在 %d筆 %+.2f 勝%.1f｜剔兩項 %d筆 %+.2f 勝%.1f" % (q.sum(), R[q].mean(), (R[q] > 0).mean() * 100, (q & ~A2).sum(), R[q & ~A2].mean(), (R[q & ~A2] > 0).mean() * 100))
print("Q 逐年差", [(int(y), round(R[(yr == y) & ~A2].mean() - R[yr == y].mean(), 2)) for y in np.unique(yr)])
rng = np.random.default_rng(2); cnt = np.bincount(inv, A2).astype(int); order = np.argsort(inv, kind="stable"); s0 = np.r_[0, np.cumsum(np.bincount(inv))]
def rnd():
    keep = al.copy()
    for q in range(len(um)):
        if cnt[q]: keep[rng.choice(order[s0[q]:s0[q + 1]], cnt[q], replace=False)] = False
    return keep
av, res = [], []
for n in range(1000):
    kk = rnd(); av.append(R[kk].mean())
    if n < 120: res.append(port(kk, idle=False)["cagr"])
t = port(~A2, idle=False)["cagr"]; a_ = R[~A2].mean()
print("Q 對照：每筆平均 %.2f，1000 次隨機 中位 %.2f 最高 %.2f 贏 %d；年化 %.1f，120 次隨機 中位 %.1f 95百分位 %.1f 贏 %d" % (a_, np.median(av), max(av), sum(a_ > np.array(av)), t, np.median(res), np.percentile(res, 95), sum(t > np.array(res))))

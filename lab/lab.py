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
pb = bt.plan_backtest
def pbt(O, Hh, L, C, V, *a, **k):
    cap['P'] = [z.values for z in (O, Hh, L, C, V)]; cap['cols'] = list(C.columns); return pb(O, Hh, L, C, V, *a, **k)
bt.plan_backtest = pbt
try: bt.run(ser, dates)
except Exception as e: print("run end", e)

import inspect
MODE = sys.argv[1]
X = cap["X"]; si, sj, rank, br, inl = (X[k] for k in ("si", "sj", "rank", "br", "inlist")); N = len(dates)
b = np.where(np.isnan(X["breadth"]), 50, X["breadth"]); mn = np.array([b[max(0, i - 9):i + 1].min() for i in range(N)])
code = np.array([bt.light_state(b[i], mn[i]) for i in range(N)]); go = np.isin(code, ["green2", "green", "rebound"])
O, H, L, C, V = cap["P"]; cols = cap["cols"]
ret, kind, days, ix = cap["sim"][(1.5, 0)]
m = go[si[ix]] & inl[ix] & ~np.isnan(ret); K = ix[m]; I, J = si[K], sj[K]; RR, D = ret[m], days[m]; rk = rank[K]; ent = O[I + 1, J]; yr = np.array([int(dates[i][:4]) for i in I])
ic = {}
for f, a, z in (("ind_twse", "公司代號", "產業別"), ("ind_tpex", "SecuritiesCompanyCode", "SecuritiesIndustryCode")):
    for r in json.load(open(f"cache/last_{f}.json")): ic[str(r[a]).strip()] = str(r[z]).strip().zfill(2)
IND = np.array([ic.get(c, "??") for c in cols]); GRP = np.array(["E" if "24" <= x <= "31" else x for x in IND]); print("Q 產業對到", (IND[J] != "??").mean().round(3), "電子占比", (GRP[J] == "E").mean().round(3))
src = inspect.getsource(bt.portfolio_sim).replace("def portfolio_sim(trades, Cv, dates, M=10,", "def psim(trades, Cv, dates, lab=None, cap_=99, new_=99, M=10,").replace("    by_day = {}\n", "    from collections import Counter\n    by_day = {}\n", 1)
a = "        for tr_ in sorted(by_day.get(t, []), key=lambda x: x[4]):\n            if len(pos) >= M:\n"
assert a in src
src = src.replace(a, "        cnt = Counter(lab[p_['j']] for p_ in pos) if lab is not None else None; nb = 0\n        for tr_ in sorted(by_day.get(t, []), key=lambda x: x[4]):\n            if len(pos) >= M or nb >= new_:\n")
a = "            if tr_[3] in held or cash < alloc * 0.999:\n"; assert a in src
src = src.replace(a, "            if tr_[3] in held or cash < alloc * 0.999 or (lab is not None and cnt[lab[tr_[3]]] >= cap_):\n")
a = "            held.add(tr_[3]); taken += 1\n"; assert a in src
src = src.replace(a, a + "            nb += 1\n            if lab is not None: cnt[lab[tr_[3]]] += 1\n")
exec(compile(src, "psim", "exec"), bt.__dict__); psim = bt.psim
def port(keep=None, RR=RR, D=D, t0=0, t1=9999, idle=False, M=10, key=None, **k):
    kp = (yr >= t0) & (yr < t1) & ~np.isnan(RR); kp = kp if keep is None else kp & keep; key = rk if key is None else key
    return psim([(int(I[q] + 1), int(I[q] + D[q]), float(RR[q]), int(J[q]), float(key[q]), float(ent[q])) for q in np.flatnonzero(kp)], C, dates, M=M, idle=bt.CORE if idle else None, slip=bt.SLIP, **k)
def line(nm, keep=None, RR=RR, D=D, **k):
    kp = np.ones(len(RR), bool) if keep is None else keep; r = (RR - bt.SLIP) * 100
    s = " ".join("%d筆%+.2f勝%.0f" % ((kp & w).sum(), np.nanmean(r[kp & w]), (r[kp & w] > 0).mean() * 100) for w in (yr > 0, yr < 2018, yr >= 2018))
    p = [port(keep, RR, D, **k), port(keep, RR, D, 0, 2018, **k), port(keep, RR, D, 2018, 9999, **k), port(keep, RR, D, idle=True, **k)]
    print("Q %-24s %s｜單獨 %s｜前 %s｜後 %s｜配0050 %s" % (nm, s, *["%s/%s(%s)" % (x.get("cagr"), x.get("mdd"), x.get("n")) for x in p]), flush=True); return p
line("現在")
rng = np.random.default_rng(7)
def ctrl(nm, tgt, f, n=80):
    r = [f() for _ in range(n)]; c = np.array([x["cagr"] for x in r]); d = np.array([x["mdd"] for x in r])
    print("Q   隨機對照 %s：年化中位 %.1f 95分位 %.1f｜回檔中位 %.1f 最好5%% %.1f｜本方法 %.1f/%.1f 年化贏 %d%% 回檔贏 %d%%" % (nm, np.median(c), np.percentile(c, 95), np.median(d), np.percentile(d, 95), tgt["cagr"], tgt["mdd"], (tgt["cagr"] > c).mean() * 100, (tgt["mdd"] > d).mean() * 100), flush=True)
if MODE == "div":
    for k in (1, 2, 3, 4): p = line(f"同產業最多{k}", lab=IND, cap_=k); k < 4 and ctrl(f"產業標籤打散{k}", p[0], lambda: port(lab=rng.permutation(IND), cap_=k), 50)
    for k in (3, 5, 7): line(f"電子股最多{k}", lab=GRP, cap_=k)
    for k in (1, 2, 3, 5): line(f"每天最多新買{k}", new_=k)
    for k, q in ((2, 2), (2, 3), (3, 3)): line(f"產業{k}+每天{q}", lab=IND, cap_=k, new_=q)
    for M in (5, 15, 20): line(f"最多持有{M}檔", M=M)
    # 選剩的順序：同一天名單照排名 vs 隨機
    ctrl("名單內隨機挑", port(), lambda: port(key=rng.random(len(rk))), 60)
if MODE == "time":
    pb1 = np.r_[np.nan, b[:-1]]; pb3 = np.r_[[np.nan] * 3, b[:-3]]
    o0, c0 = bt.CORE; r1 = np.r_[np.nan, c0[1:] / c0[:-1] - 1]; r5 = np.r_[[np.nan] * 5, c0[5:] / c0[:-5] - 1]; ma5 = np.convolve(c0, np.ones(5) / 5)[:N]
    ch = C[I, J] / C[I - 1, J] - 1; lo10 = np.nanmin(np.stack([L[np.maximum(I - q, 0), J] for q in range(10)]), 0); rng_ = np.where(H[I, J] > L[I, J], (C[I, J] - L[I, J]) / (H[I, J] - L[I, J]), .5)
    M5 = np.nanmean(np.stack([C[np.maximum(I - q, 0), J] for q in range(5)]), 0); vv = V[I, J] / np.nanmean(np.stack([V[np.maximum(I - q, 0), J] for q in range(20)]), 0)
    rel5 = (C[I, J] / C[np.maximum(I - 5, 0), J] - 1) - r5[I]
    T = {"站上季線比例比昨天高": b[I] > pb1[I], "比3天前高": b[I] > pb3[I], "0050當天漲": r1[I] > 0, "0050站上5日線": c0[I] > ma5[I], "0050當天沒大跌(>-2%)": r1[I] > -.02,
         "個股當天漲": ch > 0, "個股站上5日線": C[I, J] > M5, "個股不是今天破10日低": L[I, J] > lo10, "收在當天上半部": rng_ > .5, "個股當天沒跌停(>-6%)": ch > -.06, "5日比大盤強": rel5 > 0, "5日比大盤弱": rel5 < 0, "量縮(<0.7倍)": vv < .7, "量增(>1.5倍)": vv > 1.5}
    for n_, k in T.items():
        p = line(n_, k); dayl = n_[:2] in ("站上", "比3", "00")
        if p[0]["cagr"] > port()["cagr"] and p[1].get("cagr", -9) > port(t1=2018)["cagr"] and p[2].get("cagr", -9) > port(t0=2018)["cagr"]:
            if dayl:
                ud = np.unique(I); f = len(np.unique(I[k])) / len(ud); ctrl(n_, p[0], lambda: port(np.isin(I, ud[rng.random(len(ud)) < f])), 60)
            else: ctrl(n_, p[0], lambda: port(rng.random(len(rk)) < k.mean()), 60)
if MODE == "exit":
    from build_lowbase import TW
    ks = 1.5; cpx = C[I, J]; stop0 = None
    prev = np.vstack([C[:1], C[:-1]]); tr = np.nanmax(np.stack([H - L, abs(H - prev), abs(L - prev)]), 0)
    import pandas as pd; atr = pd.DataFrame(tr).rolling(14).mean().values[I, J]; s0 = cpx - ks * atr
    ma20 = pd.DataFrame(C).rolling(20, min_periods=10).mean().values
    def ex(hold=20, be=None, trail=None, ext=None, cut=None, tp=None, light=False, ks_=None):
        """逐日模擬；be=漲過 be ATR 後停損移到成本；trail=最高收盤－trail ATR；ext=第 20 天有賺就續抱到 ext 天、跌破月線賣；cut=(第幾天, 門檻) 還沒到門檻就出場"""
        n = len(I); r = np.full(n, np.nan); d = np.zeros(n, int); st = (s0 if ks_ is None else cpx - ks_ * atr).copy(); op = np.ones(n, bool); hc = cpx.copy(); last = ent.copy(); sell = np.zeros(n, bool)
        mx = ext or hold
        for q in range(1, mx + 1):
            t = I + q; ok = op & (t < N); tt = np.minimum(t, N - 1); o_, h_, l_, c_ = O[tt, J], H[tt, J], L[tt, J], C[tt, J]
            x = ok & sell & ~np.isnan(o_); r[x] = o_[x] / ent[x] - 1; d[x] = q; op &= ~x; ok &= ~x
            x = ok & (l_ <= st); px_ = np.minimum(st, o_); r[x] = px_[x] / ent[x] - 1; d[x] = q; op &= ~x; ok &= ~x
            v = ok & ~np.isnan(c_); last[v] = c_[v]; hc[v] = np.maximum(hc[v], c_[v])
            if tp: x = ok & (h_ >= ent + tp * atr); r[x] = np.maximum(ent + tp * atr, o_)[x] / ent[x] - 1; d[x] = q; op &= ~x; ok &= ~x
            if be: z = ok & (hc >= ent + be * atr); st[z] = np.maximum(st[z], ent[z])
            if trail: st[ok] = np.maximum(st, hc - trail * atr)[ok]
            if cut and q == cut[0]: sell |= ok & (last < ent + cut[1] * atr)
            if light: sell |= ok & np.isin(code[tt], ["red", "black"])
            if ext and q >= hold: sell |= ok & ((last <= ent) if q == hold else (last < ma20[tt, J]))
            x = op & ((q == mx) | (t >= N - 1)); r[x] = last[x] / ent[x] - 1; d[x] = q; op &= ~x
        return r - bt.COST, d
    r0, d0 = ex(); print("Q 自檢：和原本模擬相同比例 %.4f" % np.mean(np.abs(r0 - RR) < 1e-9))
    for n_, k in (("抱5天", dict(hold=5)), ("抱10天", dict(hold=10)), ("抱30天", dict(hold=30)), ("抱40天", dict(hold=40)), ("抱60天", dict(hold=60)), ("漲1.5ATR保本", dict(be=1.5)), ("漲3ATR保本", dict(be=3)), ("移動停利3ATR抱20", dict(trail=3)), ("移動停利3ATR抱60", dict(trail=3, hold=60)), ("移動停利4ATR抱60", dict(trail=4, hold=60)), ("移動停利5ATR抱60", dict(trail=5, hold=60)),
                 ("賺錢續抱到40破月線賣", dict(ext=40)), ("賺錢續抱到60破月線賣", dict(ext=60)), ("第5天沒賺就賣", dict(cut=(5, 0))), ("第10天沒賺就賣", dict(cut=(10, 0))), ("第10天沒賺賣+續抱60", dict(cut=(10, 0), ext=60)), ("停損1ATR", dict(ks_=1)), ("停損2ATR", dict(ks_=2)), ("停損1ATR續抱60", dict(ks_=1, ext=60))):
        r_, d_ = ex(**k); line(n_, None, r_, d_)

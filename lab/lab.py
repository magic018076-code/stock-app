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
m = go[si[ix]] & inl[ix] & ~np.isnan(ret); K = ix[m]; I, J = si[K], sj[K]; RR, D = ret[m], days[m]; KD = kind[m]; rk = rank[K]; ent = O[I + 1, J]; yr = np.array([int(dates[i][:4]) for i in I])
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
a = "            alloc = equity * frac / M\n"; assert a in src
src = src.replace(a, "            alloc = equity * frac / M * (WT.get((t, tr_[3]), 1.0) if WT else 1.0)\n")
bt.WT = None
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
import pandas as pd
prev = np.vstack([C[:1], C[:-1]]); TRr = np.nanmax(np.stack([H - L, abs(H - prev), abs(L - prev)]), 0); atr = pd.DataFrame(TRr).rolling(14).mean().values[I, J]
cpx = C[I, J]; s0 = cpx - 1.5 * atr
base = [port(), port(t1=2018), port(t0=2018)]
def better(p): return p[0]["cagr"] > base[0]["cagr"] and p[1].get("cagr", -9) > base[1]["cagr"] and p[2].get("cagr", -9) > base[2]["cagr"]
def enter(e, q0, hold=20):
    """自訂進場價 e（nan=沒買到）、進場日 q0（訊號後第幾天）；進場當天就檢查停損（保守）"""
    n = len(I); r = np.full(n, np.nan); d = np.zeros(n, int); op = ~np.isnan(e) & (e > s0); last = e.copy()
    for q in range(1, 25):
        t = I + q; tt = np.minimum(t, N - 1); ok = op & (t < N) & (q >= q0); o_, l_, c_ = O[tt, J], L[tt, J], C[tt, J]
        x = ok & (l_ <= s0); px_ = np.where(q == q0, s0, np.minimum(s0, o_)); px_ = np.where(np.isnan(px_), s0, px_)
        r[x] = px_[x] / e[x] - 1; d[x] = q; op &= ~x; ok &= ~x
        v = ok & ~np.isnan(c_); last[v] = c_[v]
        x = op & (q >= q0) & ((q == q0 + hold - 1) | (t >= N - 1)); r[x] = last[x] / e[x] - 1; d[x] = q; op &= ~x
    return r - bt.COST, d
if MODE == "base":
    ctrl("名單內隨機挑", base[0], lambda: port(key=rng.random(len(rk))), 150)
    ctrl("隨機挑(前半)", base[1], lambda: port(t1=2018, key=rng.random(len(rk))), 80); ctrl("隨機挑(後半)", base[2], lambda: port(t0=2018, key=rng.random(len(rk))), 80)
    for a, z in ((0, 1), (1, 3), (3, 6), (6, 12)): line(f"只買排名{a}-{z}%", (rk >= a) & (rk < z))
    for z in (1, 2, 3, 6): line(f"只買前{z}%", rk < z)
if MODE == "entry":
    o1, h1, l1, c1 = O[I + 1, J], H[I + 1, J], L[I + 1, J], C[I + 1, J]; t2 = np.minimum(I + 2, N - 1); gp = (o1 / cpx - 1) * 100; one = np.ones(len(I), int)
    r0, d0 = enter(o1, one); print("Q 自檢 %.4f" % np.mean(np.abs(r0 - RR) < 1e-9))
    def lim(x, days_=1):
        e = np.full(len(I), np.nan); q0 = one.copy(); L_ = cpx * (1 - x / 100)
        for q in range(1, days_ + 1):
            tt = np.minimum(I + q, N - 1); o_, l_ = O[tt, J], L[tt, J]; f = np.isnan(e) & (l_ < L_); e[f] = np.minimum(o_, L_)[f]; q0[f] = q
        return e, q0
    for x in (-2, 0, 1, 2, 3, 5):
        for dd in (1, 3):
            e, q0 = lim(x, dd); r_, d_ = enter(e, q0); p = line(f"掛低{x}%撐{dd}天 成交{np.mean(~np.isnan(r_)):.2f}", ~np.isnan(r_), r_, d_)
            if better(p): f = np.mean(~np.isnan(r_)); ctrl("隨機少買", p[0], lambda: port(rng.random(len(rk)) < f), 60)
    for n_, k in {"開低才買": gp <= 0, "開低1%以上": gp <= -1, "開高不超過1%": gp <= 1, "開高不超過2%": gp <= 2, "開高才買": gp > 0, "開高1%以上": gp > 1, "開低不超過2%": gp > -2, "開低不超過1%": gp > -1, "正負1%內": abs(gp) <= 1}.items():
        p = line(n_, k)
        if better(p): ctrl("隨機少買", p[0], lambda: port(rng.random(len(rk)) < k.mean()), 60)
    c2 = C[t2, J]; o2 = O[t2, J]
    for n_, e, q in (("隔天收盤買", c1, 2), ("第2天開盤買", o2, 2), ("隔天收紅第2天買", np.where(c1 > o1, o2, np.nan), 2), ("隔天收漲第2天買", np.where(c1 > cpx, o2, np.nan), 2), ("隔天收跌第2天買", np.where(c1 < cpx, o2, np.nan), 2), ("隔天過前高第2天買", np.where(c1 > H[I, J], o2, np.nan), 2)):
        r_, d_ = enter(np.where(l1 <= s0, np.nan, e) if n_ != "隔天收盤買" else np.where(c1 > s0, c1, np.nan), one * q, 19); p = line(n_, ~np.isnan(r_), r_, d_)
        if better(p): f = np.mean(~np.isnan(r_)); ctrl("隨機少買", p[0], lambda: port(rng.random(len(rk)) < f), 60)
if MODE == "size":
    def wt(nm, w, **k):
        w = np.asarray(w, float); bt.WT = {(int(I[q] + 1), int(J[q])): float(w[q]) for q in range(len(I))}; p = line(nm, **k)
        if better(p):
            def f():
                z = rng.permutation(w); bt.WT = {(int(I[q] + 1), int(J[q])): float(z[q]) for q in range(len(I))}; return port(**k)
            ctrl("權重打散", p[0], f, 50)
        bt.WT = None
    sd = 1 - s0 / ent; md = np.median(sd); lt = code[I]
    wt("依停損距離(每檔賠一樣)", np.clip(md / sd, .4, 1.6)); wt("停損近的才放大(上限1)", np.clip(md / sd, .3, 1)); wt("反過來(停損遠放大)", np.clip(sd / md, .4, 1.6))
    wt("前1%加倍其餘一半", np.where(rk < 1, 1.5, .75)); wt("前3%=1.3其餘0.7", np.where(rk < 3, 1.3, .7)); wt("排名線性", 1.4 - rk / 12 * .8)
    wt("反彈燈減半", np.where(lt == "rebound", .5, 1)); wt("綠燈1.5反彈0.75", np.where(lt == "rebound", .75, 1.5)); wt("雙綠2倍其餘1", np.where(lt == "green2", 2, 1)); wt("全部8成", np.full(len(I), .8))
    for n_ in ("green2", "green", "rebound"): line("只在" + n_, lt == n_)
if MODE == "list":
    A = {}
    on = {(int(a), int(c)) for a, c in zip(si[inl], sj[inl])}
    sk = np.array([sum((i - q, j) in on for q in range(1, 6)) for i, j in zip(I, J)]); s20 = np.array([sum((i - q, j) in on for q in range(1, 21)) for i, j in zip(I, J)])
    stp = {}
    for i, j, dd, k in zip(I, J, D, KD):
        if k == 0: stp.setdefault(int(j), []).append(int(i + dd))
    ls = np.array([min([i - x for x in stp.get(int(j), []) if x <= i] or [999]) for i, j in zip(I, J)])
    T = {"第一天上榜(前5日沒有)": sk == 0, "前5日上榜1次以上": sk >= 1, "前5日上榜3次以上": sk >= 3, "前5日天天上榜": sk == 5, "前20日上榜0-2次": s20 <= 2, "前20日上榜10次以上": s20 >= 10, "近5天停損過不買": ls > 5, "近10天停損過不買": ls > 10, "近20天停損過不買": ls > 20, "只買近10天停損過的": ls <= 10}
    for n_, k in T.items():
        p = line(n_, k)
        if better(p): ctrl("隨機少買", p[0], lambda: port(rng.random(len(rk)) < k.mean()), 60)
if MODE == "order":
    F = cap["F"]; f_ = lambda a: np.asarray(getattr(a, "values", a))
    am = pd.DataFrame(C * V / 1e5).rolling(20).mean().values[I, J]; back = lambda q: cpx / C[np.maximum(I - q, 0), J] - 1
    G = {"波動小": atr / cpx, "成交金額小": am, "5日跌多": back(5), "20日跌多": back(20), "60日跌多": back(60), "120日跌多": back(120), "量縮": V[I, J] / pd.DataFrame(V).rolling(20).mean().values[I, J]}
    for k_ in ("f5p", "t5p", "f20p", "t20p", "mb20", "mu", "d60", "rev", "yoy"):
        if k_ in F and f_(F[k_]).shape == C.shape: G[k_ + "小"] = f_(F[k_])[I, J]
    print("Q 特徵", list(F)[:60])
    g_ = pd.Series(I)
    for n_, v in G.items():
        pc = pd.Series(v).groupby(g_).rank(pct=True).fillna(.5).values
        for sgn, t_ in ((1, "先買"), (-1, "後買")):
            q = pc if sgn > 0 else 1 - pc
            for w_ in (.3, 1):
                p = line(f"{n_}{t_} 權重{w_}", key=rk / 12 * (1 - w_) + q * w_)
                if better(p): ctrl("隨機順序混入", p[0], lambda: port(key=rk / 12 * (1 - w_) + rng.random(len(rk)) * w_), 40)

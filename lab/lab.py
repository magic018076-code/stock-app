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

if MODE.startswith("rob"):
    g_ = pd.Series(I); pct = lambda v: pd.Series(v).groupby(g_).rank(pct=True).fillna(.5).values
    Rn = lambda q: C[I, J] / C[np.maximum(I - q, 0), J] - 1
    R20 = np.full(C.shape, np.nan); R20[20:] = C[20:] / C[:-20] - 1
    mix = lambda pc, w: rk / 12 * (1 - w) + pc * w
    p20 = pct(Rn(20)); KEY = mix(p20, .3)
    tri = lambda key, **k: [port(key=key, **k), port(key=key, t1=2018, **k), port(key=key, t0=2018, **k)]
    show = lambda nm, p: print("Q %-22s 全 %s/%s｜前 %s/%s｜後 %s/%s" % (nm, *[z for x in p for z in (x["cagr"], x["mdd"])]), flush=True)
if MODE == "rob1":
    show("現在", base)
    for w in (.1, .2, .3, .4, .5, .7, 1): show(f"跌20日 權重{w}", tri(mix(p20, w)))
    for q in (5, 10, 15, 25, 30, 40, 60):
        for w in (.3, .5): show(f"跌{q}日 權重{w}", tri(mix(pct(Rn(q)), w)))
if MODE == "rob2":
    # 對照：把別檔股票的 20 日漲跌拿來用（保留時間上的連續性，只打斷和這檔股票的關係）
    for w in (.3, 1):
        me = tri(mix(p20, w)); R = []
        for _ in range(100):
            pm = rng.permutation(C.shape[1]); R.append([x["cagr"] for x in tri(mix(pct(R20[I, pm[J]]), w))])
        R = np.array(R)
        print("Q 別檔漲跌對照 權重%s：全 %.1f（中位 %.1f 95分位 %.1f 最大 %.1f 贏%d%%）｜前 %.1f（中位 %.1f 贏%d%%）｜後 %.1f（中位 %.1f 贏%d%%）" % (w, me[0]["cagr"], np.median(R[:, 0]), np.percentile(R[:, 0], 95), R[:, 0].max(), (me[0]["cagr"] > R[:, 0]).mean() * 100, me[1]["cagr"], np.median(R[:, 1]), (me[1]["cagr"] > R[:, 1]).mean() * 100, me[2]["cagr"], np.median(R[:, 2]), (me[2]["cagr"] > R[:, 2]).mean() * 100), flush=True)
if MODE == "rob3":
    a, b_ = port(), port(key=KEY); ya, yb = dict(a["years"]), dict(b_["years"]); df = {y: round(yb[y] - ya[y], 1) for y in ya}
    print("Q 逐年差（新－舊）", df, "變好", sum(v > .3 for v in df.values()), "變差", sum(v < -.3 for v in df.values()))
    for y in sorted(df, key=lambda y: -df[y])[:3]: k = yr != y; print("Q 拿掉%d：舊 %s/%s 新 %s/%s" % (y, *[z for x in (port(k), port(k, key=KEY)) for z in (x["cagr"], x["mdd"])]))
    k = ~np.isin(yr, sorted(df, key=lambda y: -df[y])[:3]); print("Q 拿掉最好3年：舊 %s/%s 新 %s/%s" % tuple(z for x in (port(k), port(k, key=KEY)) for z in (x["cagr"], x["mdd"])))
    for M in (3, 5, 7, 15, 20): print("Q 最多%d檔：舊 %s/%s 新 %s/%s" % (M, *[z for x in (port(M=M), port(M=M, key=KEY)) for z in (x["cagr"], x["mdd"])]), flush=True)
    for a_, x in ((0, "偶數天"), (1, "奇數天")): k = I % 2 == a_; print("Q 只在%s買：舊 %s/%s 新 %s/%s" % (x, *[z for x in (port(k), port(k, key=KEY)) for z in (x["cagr"], x["mdd"])]), flush=True)
    for h_ in (0, 1): k = J % 2 == h_; print("Q 半數股票%d：舊 %s/%s 新 %s/%s" % (h_, *[z for x in (port(k), port(k, key=KEY)) for z in (x["cagr"], x["mdd"])]), flush=True)
    r = (RR - bt.SLIP) * 100
    for q in range(5): k = (p20 > q / 5) & (p20 <= (q + 1) / 5); print("Q 20日跌幅第%d組（1=跌最多）：%d筆 平均 %+.2f 前 %+.2f 後 %+.2f 勝 %.0f 最差5%% %.1f" % (q + 1, k.sum(), r[k].mean(), r[k & (yr < 2018)].mean(), r[k & (yr >= 2018)].mean(), (r[k] > 0).mean() * 100, np.percentile(r[k], 5)))
    for nm in ("green2", "green", "rebound"):
        k = code[I] == nm; print("Q 燈號 %s：跌多一半 %+.2f 跌少一半 %+.2f" % (nm, r[k & (p20 <= .5)].mean(), r[k & (p20 > .5)].mean()))
    vol = pct(atr / cpx); res = pct(Rn(20) / (atr / cpx)); show("跌幅÷波動 權重0.3", tri(mix(res, .3))); show("波動大先 權重0.3", tri(mix(1 - vol, .3)))
    for t in range(3): k = (vol > t / 3) & (vol <= (t + 1) / 3); print("Q 波動第%d組：跌多一半 %+.2f 跌少一半 %+.2f" % (t + 1, r[k & (p20 <= .5)].mean(), r[k & (p20 > .5)].mean()))
    c0 = [port(idle=True), port(idle=True, key=KEY)]; print("Q 配0050：舊 %s/%s 新 %s/%s" % tuple(z for x in c0 for z in (x["cagr"], x["mdd"])))
    line("新順序", key=KEY)

if MODE == "reb":
    import pandas as pd
    pc_ = pd.Series(C[I, J] / C[np.maximum(I - 20, 0), J] - 1).groupby(pd.Series(I)).rank(pct=True).fillna(.5).values
    KEY = rk / 12 * .7 + pc_ * .3; lt = code[I]; rb = lt == "rebound"; o0, c0 = bt.CORE
    def ln(nm, keep):
        k = keep; r = (RR - bt.SLIP) * 100; p = [port(k, key=KEY), port(k, key=KEY, t1=2018), port(k, key=KEY, t0=2018), port(k, key=KEY, idle=True), port(k, key=KEY, t1=2018, idle=True), port(k, key=KEY, t0=2018, idle=True)]
        q = rb & k; print("Q %-26s 反彈%d筆%+.2f｜單獨 %s｜前 %s｜後 %s｜配0050 %s｜前 %s｜後 %s" % (nm, q.sum(), r[q].mean() if q.any() else 0, *["%s/%s" % (x.get("cagr"), x.get("mdd")) for x in p]), flush=True)
    al = np.ones(len(I), bool); ln("現在", al); ln("反彈初期完全不買", ~rb)
    ma = lambda n: pd.Series(c0).rolling(n).mean().values; m20, m60, m5 = ma(20), ma(60), ma(5)
    p5 = np.r_[[np.nan] * 5, c0[5:] / c0[:-5] - 1]; b3 = np.r_[[np.nan] * 3, b[3:] - b[:-3]]
    # 反彈燈亮了第幾天、這波低點到現在幾天
    run = np.zeros(N, int)
    for i in range(1, N): run[i] = run[i - 1] + 1 if code[i] == "rebound" else 0
    low = np.array([i - (max(0, i - 9) + int(np.argmin(b[max(0, i - 9):i + 1]))) for i in range(N)])
    for nm, c in {"0050站上月線": c0 > m20, "0050在月線下": c0 <= m20, "0050站上季線": c0 > m60, "0050在季線下": c0 <= m60, "比例<20%": b < 20, "比例20%以上": b >= 20, "寬度3天在升": b3 > 0, "寬度3天在降": b3 <= 0, "反彈燈前3天": run <= 3, "反彈燈第4天後": run > 3, "0050近5日漲": p5 > 0, "0050近5日跌": p5 <= 0}.items(): ln("反彈只買:" + nm, ~rb | c[I])
    ln("反彈只買優先前10名", ~rb | (pd.Series(KEY).groupby(pd.Series(I)).rank(method="first").values <= 10)); ln("反彈只買前5名", ~rb | (pd.Series(KEY).groupby(pd.Series(I)).rank(method="first").values <= 5))
    # 反彈燈每一波：推薦股 vs 0050 同一段時間
    e5 = np.array([c0[min(i + d_, N - 1)] / o0[i + 1] - 1 for i, d_ in zip(I, D)]) * 100; r = (RR - bt.SLIP) * 100
    for nm in ("green2", "green", "rebound"):
        k = lt == nm; dd = np.unique(I[k]); sg = np.split(dd, np.flatnonzero(np.diff(dd) > 10) + 1); w = [(dates[z[0]], len(z), round(float(np.nanmean(r[k & np.isin(I, z)])), 1), round(float(np.nanmean(e5[k & np.isin(I, z)])), 1)) for z in sg]
        print("Q 每波 %s：平均 %+.2f 同期0050 %+.2f｜%d波 賺%d 贏0050 %d｜每波等權 %+.2f 對 %+.2f" % (nm, np.nanmean(r[k]), np.nanmean(e5[k]), len(w), sum(x[2] > 0 for x in w), sum(x[2] > x[3] for x in w), np.mean([x[2] for x in w]), np.mean([x[3] for x in w])))
        if nm == "rebound": print("Q 反彈各波", w)
    # 目前這一波到今天的狀況
    print("Q 最近", [(dates[i], code[i], round(float(b[i]), 1), int(run[i]), bool(c0[i] > m20[i]), bool(c0[i] > m60[i])) for i in range(N - 12, N)])

if MODE == "ma":
    import pandas as pd
    lt = code[I]; rb = lt == "rebound"; o0, c0 = bt.CORE; r = (RR - bt.SLIP) * 100
    pc_ = pd.Series(C[I, J] / C[np.maximum(I - 20, 0), J] - 1).groupby(pd.Series(I)).rank(pct=True).fillna(.5).values; KEY = rk / 12 * .7 + pc_ * .3
    dd = np.unique(I[rb]); w = np.zeros(N, int); w[dd] = np.r_[0, np.cumsum(np.diff(dd) > 10)]
    def wv(k): return [np.nanmean(r[k & (w[I] == z)]) for z in np.unique(w[I[k]])] if k.any() else [np.nan]
    f = lambda k: "%d筆%+.2f 勝%.0f（%d波 等權%+.2f 賺%d波）" % (k.sum(), np.nanmean(r[k]), (r[k] > 0).mean() * 100, len(wv(k)), np.mean(wv(k)), sum(x > 0 for x in wv(k)))
    top = pd.Series(KEY).groupby(pd.Series(I)).rank(method="first").values <= 10
    for n_ in (5, 10, 15, 20, 25, 30, 40):
        up = (c0 > pd.Series(c0).rolling(n_).mean().values)[I]
        for nm, h in (("全", yr > 0), ("前", yr < 2018), ("後", yr >= 2018)): print("Q 均線%d %s｜上 %s｜下 %s" % (n_, nm, f(rb & up & h), f(rb & ~up & h)))
        print("Q 均線%d 只看前10名｜上 %s｜下 %s" % (n_, f(rb & up & top), f(rb & ~up & top)))
        a = [port(~(rb & ~up), key=KEY, **x) for x in ({}, {"t1": 2018}, {"t0": 2018}, {"idle": True})]; print("Q 均線%d 月線下不買：%s" % (n_, [(x["cagr"], x["mdd"]) for x in a]), flush=True)
    ew = np.r_[1.0, np.cumprod(1 + np.nan_to_num(np.nanmean(np.clip(C[1:] / C[:-1] - 1, -.11, .11), axis=1)))]; up = (ew > pd.Series(ew).rolling(20).mean().values)[I]
    print("Q 全市場等權指數月線｜上 %s｜下 %s" % (f(rb & up), f(rb & ~up)))
    # 同樣筆數、隨機挑天數的對照（以日為單位）
    up = (c0 > pd.Series(c0).rolling(20).mean().values); dn = np.array([not up[d_] for d_ in dd]); m_ = np.array([np.nanmean(r[rb & (I == d_)]) for d_ in dd]); wid = w[dd]; obs = m_[~dn].mean() - m_[dn].mean()
    z = []
    for _ in range(4000):
        o_ = rng.permutation(np.unique(wid)); seq = np.concatenate([np.flatnonzero(wid == q) for q in o_]); z.append((lambda x: m_[~x].mean() - m_[x].mean())(np.roll(dn[seq], rng.integers(len(dd)))[np.argsort(seq)]))
    print("Q 日平均差 %.2f；打散波段對照 贏 %.1f%%" % (obs, (obs > np.array(z)).mean() * 100))

if MODE == "real":
    lt = code[I]; rb = lt == "rebound"
    pc_ = pd.Series(C[I, J] / C[np.maximum(I - 20, 0), J] - 1).groupby(pd.Series(I)).rank(pct=True).fillna(.5).values; KEY = rk / 12 * .7 + pc_ * .3
    rr_ = np.where(np.isnan(C[1:] / C[:-1]), np.nan, np.clip(C[1:] / C[:-1] - 1, -.11, .11)); ew = np.r_[1.0, np.cumprod(1 + np.nan_to_num(np.nanmean(rr_, axis=1)))]
    ma = np.convolve(ew, np.ones(250) / 250)[:N]; ma[:249] = np.nan; ys = np.full(N, np.nan); ys[20:] = (ma[20:] / ma[:-20] - 1) * 100
    ddm = (ew / np.array([ew[max(0, i - 249):i + 1].max() for i in range(N)]) - 1) * 100; crash = np.asarray(bt.CRASH_RULE(ys, ddm))[I]
    dist = 1 - s0 / cpx; print("Q 停損距離 中位 %.1f%% 25%% %.1f 75%% %.1f｜警示占 %.2f" % (np.median(dist) * 100, *np.percentile(dist * 100, [25, 75]), crash.mean()))
    def go_(nm, w):
        w = np.minimum(np.asarray(w, float) * np.ones(len(I)), 10); bt.WT = {(int(I[q] + 1), int(J[q])): float(w[q]) for q in range(len(I))}
        p = [port(key=KEY), port(key=KEY, t1=2018), port(key=KEY, t0=2018), port(key=KEY, idle=True), port(key=KEY, t1=2018, idle=True), port(key=KEY, t0=2018, idle=True)]
        ny = sum(1 for y, v in p[0]["years"] if v < 0); print("Q %-30s 每檔平均%4.1f%%｜單獨 %s｜前 %s｜後 %s｜配0050 %s｜前 %s｜後 %s｜賠錢年%d 年化/回檔 %.2f" % (nm, w.mean() * 10, *["%s/%s" % (x["cagr"], x["mdd"]) for x in p], ny, -p[0]["cagr"] / p[0]["mdd"]), flush=True); bt.WT = None
    half = rb | crash
    go_("回測：每檔10%", 1); go_("App現在：風險1%/減半0.5%", np.where(half, .005, .01) / dist * 10)
    for a_ in (.0075, .01, .0125, .015, .02): go_("風險%.2f%% 不減半" % (a_ * 100), a_ / dist * 10)
    for a_ in (.0125, .015, .02): go_("風險%.2f%%/減半" % (a_ * 100), np.where(half, a_ / 2, a_) / dist * 10)
    for a_ in (.0125, .015): go_("風險%.2f%% 上限10%%/減半" % (a_ * 100), np.minimum(np.where(half, a_ / 2, a_) / dist * 10, 1))
    go_("每檔10%，減半時5%", np.where(half, .5, 1)); go_("每檔10%，只有警示減半", np.where(crash, .5, 1)); go_("每檔8%", .8); go_("每檔6%", .6); go_("每檔4%", .4)

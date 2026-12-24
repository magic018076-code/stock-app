"""
每天收盤後在 GitHub Actions 執行：
1. 補齊過去約十年的全市場每日行情（證交所 MI_INDEX、櫃買中心 dailyQuotes），存在 cache/hist.json.gz
2. 計算每檔股票的「低檔盤整」指標，輸出 out/lowbase.json 給 App 下載

盤整長度的定義：從最近一個交易日往回推，收盤價的（最高－最低）／最低 一直維持在 X% 以內的交易日數。
X 分別算 10、15、20、25、30%，App 端再讓使用者挑。
"""
import gzip, json, os, re, sys, threading, time, datetime as dt, urllib.request, urllib.error
import net

UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36"
HIST = "cache/hist.json.gz"
OUT = "out/lowbase.json"
DAYS_BACK = 7300         # 往回補的日曆天數（約 20 年）
MAX_FETCH = int(os.environ.get("MAX_FETCH", "1700"))  # 單次最多請求數，避免跑太久
SLEEP = 2.2
THRESH = [10, 15, 20, 25, 30]

TW = dt.timezone(dt.timedelta(hours=8))
today = dt.datetime.now(TW).date()
TPEX_SECS = int(os.environ.get("TPEX_SECS", "420"))   # 最近的日行情最多持續重試幾秒
LAST_DAY = {}            # 最近一個交易日的股票清單（備援來源要用）


def get(url, tries=3):
    return net.getj(url, tries, 60, 15)


def n(v):
    try:
        s = str(v).replace(",", "").replace("+", "").strip()
        if s in ("", "--", "-", "X", "---"):
            return None
        return float(s)
    except Exception:
        return None


def col(fields, names, default):
    """依欄位名稱找位置（舊資料欄位順序可能不同），找不到就用預設位置"""
    fields = [str(f).replace(" ", "") for f in (fields or [])]
    for nm in names:
        for i, f in enumerate(fields):
            if f == nm:
                return i
    return default


def okcode(c):
    """一般股票（4 位數）或 ETF（00 開頭，例如 0050、00878、006208、00631L）"""
    return (len(c) == 4 and c.isdigit()) or bool(re.fullmatch(r"00\d{2,4}[A-Z]?", c))


ETF = lambda c: c.startswith("00")


def fetch_twse(d):
    j = get(f"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={d:%Y%m%d}&type=ALLBUT0999&response=json")
    if j is None:
        return None
    if j.get("stat") != "OK":
        return {}  # 休市
    t = next((t for t in j.get("tables", []) if "每日收盤行情" in (t.get("title") or "")), None)
    out = {}
    f = (t or {}).get("fields")
    iv, io, ih, il, ic = col(f, ["成交股數"], 2), col(f, ["開盤價"], 5), col(f, ["最高價"], 6), col(f, ["最低價"], 7), col(f, ["收盤價"], 8)
    for r in (t or {}).get("data", []):
        c = str(r[0]).strip()
        if not okcode(c) or len(r) <= max(iv, io, ih, il, ic):
            continue
        o, h, l, cl, v = n(r[io]), n(r[ih]), n(r[il]), n(r[ic]), n(r[iv])
        if cl is None:
            continue
        out[c] = [str(r[1]).strip(), "L", o or cl, h or cl, l or cl, cl, round((v or 0) / 1000)]
    return out


APPROX = set()      # 成交量還不是完整版的日期（用小檔或備援抓的），晚上要用大檔補正


def parse_tpex(j, d):
    """櫃買中心日行情（大檔、小檔欄位名稱略有不同）；格式不對或日期不符回傳 None，還沒公布回傳 {}"""
    if not isinstance(j, dict):
        return None
    t = (j.get("tables") or [{}])[0] or {}
    if t.get("data") and t.get("date") and re.findall(r"\d+", str(t["date"])) != [str(d.year - 1911), f"{d:%m}", f"{d:%d}"]:
        return None
    out = {}
    f = [re.sub(r"\s", "", str(x)) for x in t.get("fields") or []]
    ic, io, ih, il, iv = col(f, ["收盤"], 2), col(f, ["開盤"], 4), col(f, ["最高"], 5), col(f, ["最低"], 6), col(f, ["成交股數"], 8)
    for r in t.get("data") or []:
        c = str(r[0]).strip()
        if not okcode(c) or len(r) <= max(iv, io, ih, il, ic):
            continue
        cl, o, h, l, v = n(r[ic]), n(r[io]), n(r[ih]), n(r[il]), n(r[iv])
        if cl is None:
            continue
        out[c] = [str(r[1]).strip(), "O", o or cl, h or cl, l or cl, cl, round((v or 0) / 1000)]
    return out


TPEX = "https://www.tpex.org.tw/www/zh-tw/afterTrading/"


def fetch_tpex(d, full=False):
    """大檔 dailyQuotes（2MB，含權證，成交量含零股）常傳到一半斷線；小檔 otc?type=EW（150KB，只有股票）價格完全相同、
    成交量少了零股。最近幾天的資料兩個一起抓，大檔抓不到就先用小檔，晚上 recheck 再用大檔補正成交量。"""
    big, small = TPEX + f"dailyQuotes?date={d:%Y/%m/%d}&id=&response=json", TPEX + f"otc?date={d:%Y/%m/%d}&type=EW&id=&response=json"
    if full or (today - d).days > 3:
        return parse_tpex(net.getj(big, 3, 60, 15), d)
    got = {}

    def one(k, url):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                v = parse_tpex(json.loads(r.read().decode("utf-8")), d)
            if v is not None and (v or k not in got):
                got[k] = v
        except Exception as e:
            print(f"  櫃買{'大' if k == 'big' else '小'}檔 {d}：{e}", flush=True)

    t0 = time.time()
    while time.time() - t0 < TPEX_SECS:
        th = {k: threading.Thread(target=one, args=(k, u), daemon=True) for k, u in (("big", big), ("small", small))}
        for x in th.values():
            x.start()
        t1 = time.time()
        while time.time() - t1 < 45 and any(x.is_alive() for x in th.values()):
            if got.get("big") or (got.get("small") and time.time() - t1 > 25):
                break
            time.sleep(.2)
        if got.get("big"):
            return got["big"]
        if got.get("small"):
            APPROX.add(d.isoformat())
            print(f"  {d} 櫃買大檔抓不到，先用小檔（{len(got['small'])} 檔，價格相同、成交量不含零股）", flush=True)
            return got["small"]
        if len(got) == 2:       # 兩個都有回應但沒有資料：還沒公布或休市
            return {}
        time.sleep(5)
    if got:
        return {}
    return fetch_cnyes(d) if d == today else None


def fetch_cnyes(d):
    """櫃買中心整個連不上時的最後備援：鉅亨網今天的收盤價（已核對：收盤後價格與官方相同，成交量不含零股）"""
    h = LAST_DAY
    codes = [c for c, r in h.items() if r[1] == "O"]
    if len(codes) < 500 or dt.datetime.now(TW).strftime("%H%M") < "1430":
        return None
    out = {}
    for i in range(0, len(codes), 80):
        j = net.getj("https://ws.api.cnyes.com/ws/api/v1/quote/quotes/" + ",".join(f"TWS:{c}:STOCK" for c in codes[i:i + 80]), 3, 20, 3)
        for m in (j or {}).get("data") or []:
            c, ts = str(m.get("0", "")).split(":")[1:2], m.get("200007")
            if not c or not ts or dt.datetime.fromtimestamp(ts, TW).date() != d:
                continue        # 今天沒有成交
            cl, o, hi, lo, v = (n(m.get(k)) for k in ("6", "19", "12", "13", "800001"))
            if cl and v:
                out[c[0]] = [h[c[0]][0], "O", o or cl, hi or cl, lo or cl, cl, round(v)]
    print(f"  {d} 櫃買中心連不上，改用鉅亨網：{len(out)}／{len(codes)} 檔", flush=True)
    if len(out) < len(codes) * .85:
        return None             # 不完整就不要用
    APPROX.add(d.isoformat())
    return out


def load_hist():
    if os.path.exists(HIST):
        with gzip.open(HIST, "rt", encoding="utf-8") as f:
            return json.load(f)
    return {"days": {}, "closed": []}


def save_hist(h):
    os.makedirs("cache", exist_ok=True)
    with gzip.open(HIST, "wt", encoding="utf-8") as f:
        json.dump(h, f, ensure_ascii=False, separators=(",", ":"))


# 週六補班的交易日（已和證交所官方交易日曆逐月核對，2006/12 起共 22 天；2019 年起週六補班不再開市）
SAT = set("""2007-03-03 2007-04-14 2007-06-23 2007-09-29 2009-01-10 2009-01-17 2009-06-06 2010-02-06 2012-02-04 2012-03-03 2012-12-22
2013-02-23 2013-09-14 2014-12-27 2016-01-30 2016-06-04 2016-09-10 2017-02-18 2017-06-03 2017-09-30 2018-03-31 2018-12-22""".split())


def settled(k, now=None):
    """這一天的行情是否已定案：當天 21:30 以後（盤後定價、鉅額交易都已計入成交量）"""
    now = now or dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).replace(tzinfo=None)
    return now >= dt.datetime.fromisoformat(k) + dt.timedelta(hours=21, minutes=30)


def recheck(h):
    """太早抓的日子成交量會偏少，定案後重抓一次（最近 40 天內、還沒確認過的）"""
    final = set(h.get("final", []))
    lo = (today - dt.timedelta(days=40)).isoformat()
    todo = [k for k in sorted(h["days"], reverse=True) if k >= lo and k not in final and settled(k)]
    n = 0
    for k in todo:
        d = dt.date.fromisoformat(k)
        a = fetch_twse(d); time.sleep(SLEEP)
        b = fetch_tpex(d, full=True); time.sleep(SLEEP)
        if not a or not b:
            print(" ", k, "定案重抓失敗，保留原資料，下次再試", flush=True)
            continue
        new = {**a, **b}
        n += sum(1 for c, v in new.items() if h["days"][k].get(c, [0] * 7)[2:] != v[2:])
        h["days"][k] = {**h["days"][k], **new}
        final.add(k)
    h["final"] = sorted(k for k in final if k >= lo)
    print(f"定案核對：{len(todo)} 天，更新 {n} 筆", flush=True)


def update(h):
    closed = set(h["closed"])
    want = []
    for i in range(DAYS_BACK):
        d = today - dt.timedelta(days=i)
        k = d.isoformat()
        if (d.weekday() >= 5 and k not in SAT) or k in closed or k in h["days"]:
            continue
        want.append(d)
    print(f"需要補 {len(want)} 天", flush=True)
    fetched = 0
    if h["days"]:
        LAST_DAY.update(h["days"][max(h["days"])])
    for d in want:  # 新的日期先抓
        if fetched + 2 > MAX_FETCH:
            print("本次請求數到上限，下次再補", flush=True)
            os.makedirs("cache", exist_ok=True)
            open("cache/more.flag", "w").write("price")
            break
        k = d.isoformat()
        a = fetch_twse(d); time.sleep(SLEEP)
        b = fetch_tpex(d); time.sleep(SLEEP)
        fetched += 2
        if a is None or b is None:
            print(" ", k, "抓取失敗，下次重試", flush=True)
            continue
        if not a and not b:
            # 休市；今天、昨天可能只是還沒公布，不要記成休市
            if (today - d).days >= 2:
                closed.add(k)
            print(" ", k, "無資料", flush=True)
            continue
        if (not a or not b) and (today - d).days < 30:
            print(" ", k, "只有一個市場有資料，下次重試", flush=True)
            continue
        if not a or not b:
            print(" ", k, "只有", "上市" if a else "上櫃", "有資料（舊資料缺漏，先用單一市場）", flush=True)
        a.update(b)
        h["days"][k] = a
        if settled(k) and k not in APPROX:
            h.setdefault("final", []).append(k)
        print(" ", k, len(a), "檔", flush=True)
        if fetched % 400 == 0:
            h["closed"] = sorted(closed); save_hist(h)
    recheck(h)
    etf_backfill(h)
    # 只保留需要的期間
    cut = (today - dt.timedelta(days=DAYS_BACK + 10)).isoformat()
    h["days"] = {k: v for k, v in h["days"].items() if k >= cut}
    h["closed"] = sorted(c for c in closed if c >= cut)
    return h


def etf_backfill(h):
    """以前只存一般股票，ETF 的歷史要把每一天重新抓一次補上（新抓的日子本來就有 ETF）。
    排程那兩輪只補 15 分鐘，先發布當天資料；接力輪次每輪 2.5 小時，還沒補完寫 more.flag。"""
    done = set(h.get("etf_done2", []))
    # 0050、0056 這種 4 位數 ETF 以前就有存，要用「有沒有 5 位數以上的 ETF（00878、006208…）」判斷這天補過沒
    new_days = [k for k, v in h["days"].items() if any(ETF(c) and len(c) > 4 for c in v)]
    done.update(new_days)
    done.update(k for k in h["days"] if k < "2010-01-01")   # 5 位數以上代號的 ETF 最早 2011 年左右才掛牌，之前不用補
    todo = sorted((k for k in h["days"] if k not in done), reverse=True)
    budget = int(os.environ.get("ETF_SECS") or ("9000" if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" else "900"))
    t0, n = time.time(), 0
    for k in todo:
        if time.time() - t0 > budget:
            break
        d = dt.date.fromisoformat(k)
        a = fetch_twse(d); time.sleep(SLEEP)
        b = fetch_tpex(d); time.sleep(SLEEP)
        if a is None or b is None:
            print(" ", k, "ETF 抓取失敗，下次重試", flush=True)
            continue
        add = {c: v for c, v in {**a, **b}.items() if ETF(c)}
        h["days"][k].update(add)
        done.add(k); n += 1
        if n % 20 == 0:
            print(f"  ETF {k}：{len(add)} 檔（已補 {n} 天）", flush=True)
        if n % 300 == 0:
            h["etf_done2"] = sorted(done); save_hist(h)
    left = len([k for k in h["days"] if k not in done])
    h["etf_done2"] = sorted(d for d in done if d in h["days"])
    h.pop("etf_done", None)
    print(f"ETF 歷史：已補 {len(h['etf_done2'])} 天，還有 {left} 天", flush=True)
    if left:
        os.makedirs("cache", exist_ok=True)
        with open("cache/more.flag", "a") as f:
            f.write("etf")


def trail_len(closes, pct):
    """從最後一天往回，收盤價區間維持在 pct% 以內的交易日數"""
    hi = lo = closes[-1]
    cnt = 0
    for c in reversed(closes):
        hi, lo = max(hi, c), min(lo, c)
        if (hi - lo) / lo * 100 > pct:
            break
        cnt += 1
    return cnt


_IND = {}


def fetch_ind_cached():
    return _IND


def fetch_warn():
    """處置股（被交易所限制交易的股票）：不列入建議買進。回傳 {代號: 原因}"""
    import re
    out = {}
    for url, why in (("https://openapi.twse.com.tw/v1/announcement/punish", "處置股"),
                     ("https://www.tpex.org.tw/openapi/v1/tpex_disposal_information", "處置股")):
        try:
            j = net.last("warn_" + url.split("/")[2], get(url, tries=2))     # 抓不到就沿用上一次的，避免處置股混進推薦
            n0 = len(out)
            for r in j or []:
                for k, v in r.items():
                    if ("Code" in k or "代號" in k) and re.fullmatch(r"\d{4}", str(v).strip()):
                        out[str(v).strip()] = why
                        break
            print(f"  {why} {url.split('/')[2]}：{len(out) - n0} 檔", flush=True)
        except Exception as e:
            print("  處置股資料失敗", e, flush=True)
    return out


def fetch_industry():
    """上市、上櫃公司的產業別代碼（App 用來分科技股／傳產股／金融股）"""
    out = {}
    j = net.last("ind_twse", get("https://openapi.twse.com.tw/v1/opendata/t187ap03_L"))
    for r in j or []:
        c, ic = str(r.get("公司代號", "")).strip(), str(r.get("產業別", "")).strip()
        if c and ic:
            out[c] = ic.zfill(2)
    j = net.last("ind_tpex", get("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"))
    for r in j or []:
        c, ic = str(r.get("SecuritiesCompanyCode", "")).strip(), str(r.get("SecuritiesIndustryCode", "")).strip()
        if c and ic:
            out[c] = ic.zfill(2)
    print(f"產業別：{len(out)} 家", flush=True)
    _IND.update(out)
    return out


def adj_series(h, ev):
    """每檔股票的日資料（含日期），價格已做除權息還原：{代號: [[日期, 名稱, 市場, 開, 高, 低, 收, 量], ...]}"""
    import build_adjust
    dates = sorted(h["days"])
    series = {}
    for d in dates:
        for c, r in h["days"][d].items():
            series.setdefault(c, []).append([d] + list(r))
    if ev:
        for c, rows in series.items():
            e = ev.get(c)
            if not e:
                continue
            fs = build_adjust.factors([r[0] for r in rows], e)
            for r, f in zip(rows, fs):
                if f != 1.0:
                    r[3], r[4], r[5], r[6] = r[3] * f, r[4] * f, r[5] * f, r[6] * f
    # 剩下的資料斷層自動還原：台股有漲跌幅限制（10%，2015/6 前 7%），相鄰兩個交易日收盤差超過 11%
    # 只可能是沒抓到的減資、合併換股等（例如上櫃減資）。新掛牌前 5 天沒有漲跌幅限制，不處理。
    fixed = 0
    for c, rows in series.items():
        lim = 0.35 if ETF(c) else 0.11       # ETF：槓桿、海外 ETF 漲跌可能超過 11%，只處理分割（例如 0050 一拆四）
        k = len(rows) - 1
        while k >= 1:
            a_, b_ = rows[k - 1][6], rows[k][6]
            if a_ and b_ and k >= 6 and abs(b_ / a_ - 1) > lim:
                ratio = b_ / a_
                for r in rows[:k]:
                    r[3], r[4], r[5], r[6] = r[3] * ratio, r[4] * ratio, r[5] * ratio, r[6] * ratio
                fixed += 1
            k -= 1
    if fixed:
        print(f"自動還原資料斷層：{fixed} 處", flush=True)
    # 沒有成交的日子：早年櫃買中心把價格記成 0，不是真的價格。
    # 照看盤軟體的慣例，價格維持前一天收盤、成交量記 0（不能直接刪掉：會讓季線等指標中斷）
    zero = 0
    for c in list(series):
        rows, prev = [], None
        for r in series[c]:
            if r[6] and r[6] > 0:
                prev = r[6]
                if not (r[3] and r[3] > 0): r[3] = r[6]
                if not (r[4] and r[4] > 0): r[4] = max(r[3], r[6])
                if not (r[5] and r[5] > 0): r[5] = min(r[3], r[6])
                rows.append(r)
            elif prev:
                rows.append([r[0], r[1], r[2], prev, prev, prev, prev, 0])
                zero += 1
        series[c] = rows
    print(f"沒有成交（價格為 0）的資料改用前一天收盤：{zero} 筆", flush=True)
    return series


def compute(h, fund=None, series=None):
    dates = sorted(h["days"])
    if not dates:
        return None
    if series is None:
        series = adj_series(h, None)
    series = {c: [r[1:] for r in rows] for c, rows in series.items()}  # 去掉日期欄，沿用原本格式
    last = dates[-1]
    ind = fetch_industry()
    items = []
    for c, rs in series.items():
        if len(rs) < 60 or c not in h["days"][last] or c.startswith("00"):  # 排除 ETF
            continue
        name, mkt = rs[-1][0], rs[-1][1]
        cl = [r[5] for r in rs]
        hi = [r[3] for r in rs]
        lo = [r[4] for r in rs]
        vo = [r[6] for r in rs]
        px = cl[-1]
        y_hi, y_lo = max(hi[-250:]), min(lo[-250:])
        pos = (px - y_lo) / (y_hi - y_lo) * 100 if y_hi > y_lo else 50
        dd = (px / y_hi - 1) * 100 if y_hi else 0
        lens = {str(p): trail_len(cl, p) for p in THRESH}
        L = lens["20"]
        base = cl[-max(L, 1):]
        v20 = sum(vo[-20:]) / min(20, len(vo))
        v120 = sum(vo[-120:]) / min(120, len(vo))
        ma20 = sum(cl[-20:]) / min(20, len(cl))
        ma60 = sum(cl[-60:]) / min(60, len(cl))
        prev = cl[-61:-1] if len(cl) > 60 else cl[:-1]
        # 季線（60 日均線）相關：給「即將起漲」用
        m60p = sum(cl[-65:-5]) / 60 if len(cl) >= 65 else ma60       # 5 天前的季線，看方向
        u60 = 0                                                       # 收盤連續在季線下的天數（不含今天）
        for k in range(len(cl) - 2, max(len(cl) - 250, 59), -1):
            if cl[k] < sum(cl[k - 59:k + 1]) / 60:
                u60 += 1
            else:
                break
        near60 = len(cl) >= 65 and ma60 * 0.88 <= px <= ma60 * 1.02 and pos <= 60 and v20 >= 100
        if lens["30"] < 63 and not near60:  # 不是低檔盤整、也不在季線附近，App 不會用到，省流量
            continue
        items.append({
            "c": c, "n": name, "m": mkt, "px": px,
            "ch": round((px / cl[-2] - 1) * 100, 2) if len(cl) > 1 and cl[-2] else 0,
            "len": lens,                                  # 各振幅門檻下的盤整天數
            "pos": round(pos, 1),                         # 一年區間位置 0=最低 100=最高
            "dd": round(dd, 1),                           # 距一年高點 %
            "bhi": max(base), "blo": min(base),           # 20% 門檻下盤整區間的上下緣
            "v20": round(v20), "v120": round(v120),
            "gap": round(abs(ma20 - ma60) / ma60 * 100, 2) if ma60 else 0,  # 均線糾結程度
            "bo": 1 if prev and px > max(prev) else 0,    # 今天收盤突破前 60 日最高
            "nd": len(rs),
            "m60": round(ma60, 2), "m60p": round(m60p, 2), "m20": round(ma20, 2),
            "s59": round(sum(cl[-59:]), 2),                # 最近 59 天收盤合計：App 盤中用即時價算今天的季線
            "u60": u60,
            "ic": ind.get(c, ""),                          # 產業別代碼
            **{k: v for k, v in ((fund or {}).get("s", {}).get(c, {})).items() if k in ("pe", "dy", "pb", "rvy", "rvm", "f5", "f20", "f60", "fs", "t5", "t20", "t60", "ts")},
        })
    return {"date": last, "days": len(dates), "generated": dt.datetime.now(TW).strftime("%Y-%m-%d %H:%M"), "items": items}


def week_key(d):
    x = dt.date.fromisoformat(d)
    return (x - dt.timedelta(days=x.weekday())).isoformat()


def agg(bars, key):
    """把日 K 合成週 K／月 K（日期用該期間最後一個交易日，和 App 一致）"""
    out, cur, k0 = [], None, None
    for b in bars:
        k = key(b[0])
        if k != k0:
            if cur:
                out.append(cur)
            k0, cur = k, list(b)
        else:
            cur[0] = b[0]; cur[2] = max(cur[2], b[2]); cur[3] = min(cur[3], b[3]); cur[4] = b[4]; cur[5] += b[5]
    if cur:
        out.append(cur)
    return out


def write_daily(h, series):
    """全市場最後一天收盤（App 一打開先用這份，證交所／櫃買中心的官方資料到了再更新）。
    格式和 App 的 daily.rows 相同：[名稱, 市場, 收, 漲跌, 開, 高, 低, 量(張), 成交金額(估計)]"""
    last, rows = max(h["days"]), {}
    for c, v in h["days"][last].items():
        nm, mk, o, hi, lo, cl, vol = v
        if not cl or cl <= 0:
            continue
        rs = series.get(c) or []
        ch = round(cl - cl * rs[-2][6] / rs[-1][6], 2) if len(rs) > 1 and rs[-1][0] == last and rs[-1][6] else 0   # 用還原價算，除權息日才對
        rows[c] = [nm, "上市" if mk == "L" else "上櫃", cl, ch, o, hi, lo, vol, round((o + hi + lo + cl) / 4 * vol * 1000)]
    json.dump({"date": last, "rows": rows}, open("out/daily.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"收盤檔：{last} {len(rows)} 檔", flush=True)


def write_kfiles(h, rv=None, fi=None, series=None):
    """每檔股票輸出一個 K 線檔（日 K 最近 500 天、週 K 最近 156 週、月 K 最近 120 個月），App 一次下載就能畫圖"""
    dates = sorted(h["days"])
    if series is None:
        series = adj_series(h, None)
    series = {c: [[r[0], r[3], r[4], r[5], r[6], r[7]] for r in rows] for c, rows in series.items()}
    os.makedirs("out/k", exist_ok=True)
    pk = lambda b: [int(b[0].replace("-", "")), round(b[1], 2), round(b[2], 2), round(b[3], 2), round(b[4], 2), int(b[5])]
    n = 0
    for c, bars in series.items():
        if c not in h["days"][dates[-1]]:
            continue  # 已下市或停牌太久
        # 各年份的日 K（App 往前看時才下載）
        os.makedirs(f"out/kd/{c}", exist_ok=True)
        yrs = {}
        for b in bars:
            yrs.setdefault(b[0][:4], []).append(pk(b))
        for y, bs in yrs.items():
            with open(f"out/kd/{c}/{y}.json", "w") as f:
                json.dump(bs, f, separators=(",", ":"))
        res = {"d": [pk(b) for b in bars[-500:]], "y0": int(min(yrs)),
               "rv": (rv or {}).get(c, []),
               "fi": (fi or {}).get(c, []),
               "w": [pk(b) for b in agg(bars[-156 * 5 - 25:], week_key)[-156:]],
               "m": [pk(b) for b in agg(bars, lambda d: d[:7])[-120:]]}
        with open(f"out/k/{c}.json", "w") as f:
            json.dump(res, f, separators=(",", ":"))
        n += 1
    print(f"K 線檔：{n} 檔", flush=True)


def main():
    if os.path.exists("cache/more.flag"):
        os.remove("cache/more.flag")
    h = load_hist()
    h = update(h)
    save_hist(h)
    fund, rvh, fi = {}, {}, {}
    try:
        import build_fund
        fund, rvh, fi = build_fund.run(sorted(h["days"]))
    except Exception as e:
        print("基本面／籌碼資料失敗（不影響低檔盤整）", e, flush=True)
    ev = {}
    try:
        import build_adjust
        ev = build_adjust.update(min(h["days"]))
    except Exception as e:
        print("除權息資料失敗（先用原始股價）", e, flush=True)
    series = adj_series(h, ev)
    res = compute(h, fund, series)
    if not res:
        print("沒有資料"); sys.exit(1)
    os.makedirs("out", exist_ok=True)
    try:
        import backtest
        try:
            import build_fx
            build_fx.run()
        except Exception as e:
            print("匯率失敗", e, flush=True)
        try:
            import build_global
            build_global.run()
        except Exception as e:
            print("美股失敗", e, flush=True)
        try:
            import build_futures
            build_futures.run()
        except Exception as e:
            print("期貨失敗", e, flush=True)
        backtest.maybe_run(series, sorted(h["days"]), force=os.environ.get("FORCE_BT") == "1")
        warn = fetch_warn()
        ai = backtest.score_today(series, sorted(h["days"]), fund, {x["c"]: x.get("ic", "") for x in res["items"]} | fetch_ind_cached(), warn=warn)
        try:
            backtest.brk_today(series, sorted(h["days"]), fund, fetch_ind_cached(), warn)
        except Exception as e:
            import traceback
            traceback.print_exc()
            print("即將突破名單失敗", e, flush=True)
        for it in res["items"]:
            if it["c"] in ai:
                it["ai"] = ai[it["c"]]          # 數據分數（0～100 百分位）
    except Exception as e:
        print("回測／數據評分失敗（不影響其他資料）", e, flush=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
    write_daily(h, series)
    try:
        import build_mkt
        build_mkt.run(sorted(h["days"]))
    except Exception as e:
        print("市場檔失敗（App 會改連官方網站）", e, flush=True)
    write_kfiles(h, rvh, fi, series)
    print(f"完成：{res['date']}，共 {res['days']} 個交易日，{len(res['items'])} 檔", flush=True)


if __name__ == "__main__":
    main()

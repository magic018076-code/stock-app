"""
台指期貨（TXF）三大法人未平倉口數（期交所，可下載的歷史約 2 年）
外資多空未平倉淨額＝外資在台指期押多（正）還是押空（負）。
存在 cache/fut.json：{日期: [外資淨未平倉, 投信, 自營商]}（口）；輸出到 ai.json 的 fut 欄位給 App 顯示。
歷史太短不能做 20 年驗證，只當參考。
"""
import datetime as dt, json, os, time, urllib.parse, urllib.request

UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36"
FUT = "cache/fut.json"
TW = dt.timezone(dt.timedelta(hours=8))
WHO = {"外資": 0, "外資及陸資": 0, "投信": 1, "自營商": 2}


def fetch(a, b):
    data = urllib.parse.urlencode({"queryStartDate": f"{a:%Y/%m/%d}", "queryEndDate": f"{b:%Y/%m/%d}", "commodityId": "TXF"}).encode()
    for i in range(3):
        try:
            req = urllib.request.Request("https://www.taifex.com.tw/cht/3/futContractsDateDown", data=data, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                txt = r.read().decode("big5", "replace")
            break
        except Exception as e:
            print("  期貨 retry", e, flush=True)
            time.sleep(10)
    else:
        return {}
    out = {}
    for line in txt.splitlines()[1:]:
        p = line.split(",")
        if len(p) < 14 or len(p[0]) != 10:
            continue
        k = WHO.get(p[2].strip())
        if k is None:
            continue
        try:
            out.setdefault(p[0].replace("/", "-"), [0, 0, 0])[k] = int(float(p[13]))   # 多空未平倉口數淨額
        except ValueError:
            pass
    return {d: v for d, v in out.items() if any(v)}     # 全部是 0＝未平倉還沒公布，不要存


def fetch_until(a, b):
    """查詢區間包含還沒公布的日子時，期交所會整批回傳錯誤頁，所以結束日往前退，直到抓到資料"""
    for k in range(6):
        e = b - dt.timedelta(days=k)
        if e < a:
            break
        got = fetch(a, e)
        if got:
            return got
        time.sleep(3)
    return {}


def run():
    db = {}
    if os.path.exists(FUT):
        try:
            db = json.load(open(FUT, encoding="utf-8"))
        except Exception:
            db = {}
    db = {d: v for d, v in db.items() if any(v)}
    today = dt.datetime.now(TW).date()
    start = today - dt.timedelta(days=40) if len(db) > 200 else today - dt.timedelta(days=730)
    a = start
    while a <= today:                         # 一次最多抓一年
        b = min(today, a + dt.timedelta(days=364))
        db.update(fetch_until(a, b))
        a = b + dt.timedelta(days=1)
        time.sleep(3)
    os.makedirs("cache", exist_ok=True)
    json.dump(db, open(FUT, "w", encoding="utf-8"), separators=(",", ":"))
    days = sorted(db)
    print(f"期貨未平倉：{len(days)} 天，最新 {days[-1] if days else '無'} {db[days[-1]] if days else ''}", flush=True)
    if len(days) < 25:
        return None
    f = [db[d][0] for d in days]
    sm = {"date": days[-1], "f": f[-1], "t": db[days[-1]][1], "d": db[days[-1]][2], "c5": f[-1] - f[-6], "c20": f[-1] - f[-21],
            "mn": min(f), "mx": max(f), "pr": round(sum(1 for x in f if x <= f[-1]) / len(f) * 100),   # 在近 2 年的百分位
            "h": [[int(d.replace("-", "")), db[d][0]] for d in days[-120:]]}
    json.dump(sm, open("cache/fut_sum.json", "w", encoding="utf-8"), separators=(",", ":"))
    return sm

"""
美股資料（美國聯準會 FRED，2006 年起每日）
- VIXCLS：VIX 恐慌指數（越高越恐慌）
- NASDAQCOM：那斯達克綜合指數
存在 cache/global.json：{序列: {日期: 值}}。
台股某天收盤時，只看得到「美國前一個交易日」的收盤，所以對齊時只用日期比台股早的資料。
"""
import json, os, time, urllib.request

FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}&cosd=2006-01-01"
SERIES = {"vix": "VIXCLS", "nq": "NASDAQCOM"}
GL = "cache/global.json"


def fetch(sid):
    for i in range(4):
        try:
            req = urllib.request.Request(FRED.format(sid), headers={"User-Agent": "curl/8.5.0"})   # 瀏覽器 UA 會被擋
            with urllib.request.urlopen(req, timeout=60) as r:
                out = {}
                for line in r.read().decode("utf-8", "replace").splitlines()[1:]:
                    p = line.split(",")
                    if len(p) == 2:
                        try:
                            out[p[0]] = float(p[1])
                        except ValueError:
                            pass
                return out
        except Exception as e:
            print("  美股 retry", sid, e, flush=True)
            time.sleep(10 + i * 10)
    return {}


def run():
    db = {}
    if os.path.exists(GL):
        try:
            db = json.load(open(GL, encoding="utf-8"))
        except Exception:
            db = {}
    for k, sid in SERIES.items():
        got = fetch(sid)
        db.setdefault(k, {}).update(got)
        ks = sorted(db[k])
        print(f"美股 {k}：{len(ks)} 天，最新 {ks[-1] if ks else '無'} {db[k][ks[-1]] if ks else ''}", flush=True)
    os.makedirs("cache", exist_ok=True)
    json.dump(db, open(GL, "w", encoding="utf-8"), separators=(",", ":"))
    return db


def aligned(dates, key):
    """對齊台股交易日：每天用「日期比台股早」的最近一筆美股資料"""
    try:
        db = json.load(open(GL, encoding="utf-8")).get(key, {})
    except Exception:
        db = {}
    ks = sorted(db)
    out, j, last = [], 0, None
    for d in dates:
        while j < len(ks) and ks[j] < d:
            last = db[ks[j]]; j += 1
        out.append(last)
    return out

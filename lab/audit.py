import sys, glob, gzip, json, os
sys.path.insert(0, "scripts")
import build_lowbase as bl, build_margin as bm, build_fund as bf
h = bl.load_hist(); D = sorted(h["days"]); print("Q 交易日", len(D), D[0], D[-1])
for f in sorted(glob.glob("cache/*")): print("Q 檔", f, os.path.getsize(f))
def rep(nm, db, frm=None):
    days = [d for d in D if d >= (frm or min(k for k in db))]
    miss = [d for d in days if d not in db]; emp = [d for d in days if d in db and not db[d]]
    low = [(d, len(db[d]), len(h["days"][d])) for d in days if db.get(d) and len(db[d]) < 0.6 * sum(1 for c in h["days"][d] if len(c) == 4)]
    print("Q", nm, "範圍", min(db), max(db), "應有", len(days), "缺", len(miss), miss[-12:], "空", len(emp), emp[-15:], "不完整", len(low), low[-15:])
    return miss, emp, low
m = bf.load("cache/margin.json.gz", {}); a, b, c = rep("融資", m)
for fn in ("cache/insti.json.gz",):
    try: i = bf.load(fn, {}); rep("法人", i); 
    except Exception as e: print("Q 法人讀不到", e)
bad = sorted(set(a + b + [x[0] for x in c]))[-8:]
for d in bad:
    for u in (f"https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={d.replace('-','')}&selectType=ALL&response=json", f"https://www.tpex.org.tw/www/zh-tw/margin/balance?date={d.replace('-','/')}&response=json"):
        try:
            j = bf.getj(u, 2, 30); print("Q 官方", d, u[12:16], j and j.get("stat"), [(len(t.get("fields") or []), len(t.get("data") or [])) for t in (j or {}).get("tables") or []], (j or {}).get("date"))
        except Exception as e: print("Q 官方失敗", d, e)
        __import__("time").sleep(2.5)
for d in ("2026-11-19", "2026-11-20"): print("Q", d, len(m[d]), sum(v[0] for v in m[d].values()))
import re
for f in ("fx", "global", "futures"):
    for p in glob.glob(f"cache/{f}*"):
        o = json.load(gzip.open(p, "rt") if p.endswith("gz") else open(p)); print("Q", p, type(o).__name__, len(o), str(o)[:200].replace("\n", " "), "…", str(o)[-160:])
        for nm, s in (o.items() if isinstance(o, dict) and all(isinstance(v, dict) for v in list(o.values())[:3]) else [("", o)]):
            if isinstance(s, dict) and s and re.match(r"\d{4}-\d\d-\d\d", min(s)): 
                ms = [d for d in D[-250:] if d >= min(s) and d not in s]; print("Q  ", f, nm, min(s), max(s), "近250天缺", len(ms), ms[-12:])

"""App 其他頁面要用的市場資料，由雲端先整理成小檔，手機不用再直接連證交所／櫃買中心的大檔：
- out/info.json  公司基本資料：{rows: {代號: [市場, 產業代碼, 上市日, 公司名稱, 董事長, 資本額, 網址, 簡稱]}, nl, no}
- out/flows.json 全市場三大法人買賣超（元）、融資融券餘額，格式同 App 的 flows
- out/chip.json  每檔最近一天的三大法人（張）與融資融券：{day, m, mday, mg}
抓不到官方資料時沿用 cache 裡上一次的結果。"""
import json, os, time
from build_fund import getj, n, load, INSTI
from build_margin import MARGIN

SLEEP = 2.5


def keep(name, val):
    """抓到就更新快取；沒抓到就用上一次的"""
    p = f"cache/mkt_{name}.json"
    if val:
        json.dump(val, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    elif os.path.exists(p):
        val = json.load(open(p, encoding="utf-8"))
        print(f"  {name} 沿用上一次的資料", flush=True)
    if val:
        json.dump(val, open(f"out/{name}.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    return val


def info():
    g = lambda r, k: str(r.get(k) or "").strip()
    L = {g(r, "公司代號"): ["上市", g(r, "產業別"), g(r, "上市日期"), g(r, "公司名稱"), g(r, "董事長"), n(r.get("實收資本額")), g(r, "網址"), g(r, "公司簡稱")]
         for r in getj("https://openapi.twse.com.tw/v1/opendata/t187ap03_L") or []}
    O = {g(r, "SecuritiesCompanyCode"): ["上櫃", g(r, "SecuritiesIndustryCode"), g(r, "DateOfListing"), g(r, "CompanyName"), g(r, "Chairman"), n(r.get("Paidin.Capital.NTDollars")), g(r, "WebAddress"), g(r, "CompanyAbbreviation")]
         for r in getj("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O") or []}
    if len(L) < 800 or len(O) < 600:      # 少一邊就不要覆蓋完整的舊資料
        print(f"  公司資料不完整：上市 {len(L)}、上櫃 {len(O)}", flush=True)
        return None
    return {"rows": {**L, **O}, "nl": len(L), "no": len(O)}


def flows_day(d):
    ymd = d.replace("-", "")
    out = {"day": d}
    j = getj(f"https://www.twse.com.tw/rwd/zh/fund/BFI82U?type=day&dayDate={ymd}&response=json", 2, 30) or {}
    time.sleep(SLEEP)
    a = j.get("data") or []
    if a:
        g = lambda k: sum(n(r[3]) or 0 for r in a if str(r[0]).strip().startswith(k))   # 用開頭比對：外資那列的名稱也含「自營商」
        out["l"] = [g("外資"), g("投信"), g("自營商"), g("合計")]
        out["lDay"] = d
    j = getj(f"https://www.tpex.org.tw/www/zh-tw/insti/summary?date={d.replace('-', '/')}&response=json", 2, 30) or {}
    time.sleep(SLEEP)
    a = ((j.get("tables") or [{}])[0] or {}).get("data") or []
    if a:
        g = lambda k: next((n(r[3]) for r in a if str(r[0]).strip() == k), None)
        out["o"] = [g("外資及陸資合計"), g("投信"), g("自營商合計"), g("三大法人合計*")]
    j = getj(f"https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={ymd}&selectType=MS&response=json", 2, 30) or {}
    time.sleep(SLEEP)
    a = ((j.get("tables") or [{}])[0] or {}).get("data") or []
    for k, w in (("mf", "融資金額"), ("ms", "融券")):
        r = next((r for r in a if w in str(r[0])), None)
        if r and n(r[5]) is not None:
            out[k] = [n(r[5]), n(r[5]) - (n(r[4]) or 0)]
            out["mDay"] = d
    return out


def flows(dates):
    new = flows_day(dates[-1])
    if "l" not in new or "o" not in new:
        return None
    if "mf" not in new or "ms" not in new:       # 融資晚上才公布：先用前一天的，日期另外標
        old = flows_day(dates[-2])
        for k in ("mf", "ms", "mDay"):
            if k in old:
                new[k] = old[k]
    return new


def chip():
    ins, mg = load(INSTI, {}), load(MARGIN, {})
    a = sorted(d for d in ins if ins[d])
    b = sorted(d for d in mg if mg[d])
    if not a or len(b) < 2:
        return None
    pv = mg[b[-2]]
    return {"day": a[-1], "m": {c: [v[0], v[1], v[2], sum(v[:3])] for c, v in ins[a[-1]].items()},
            "mday": b[-1], "mg": {c: [v[0], v[0] - pv.get(c, v)[0], v[1], v[1] - pv.get(c, v)[1], v[2]] for c, v in mg[b[-1]].items()}}


def run(dates):
    os.makedirs("out", exist_ok=True)
    for name, fn in (("info", info), ("flows", lambda: flows(dates)), ("chip", chip)):
        try:
            v = fn()
        except Exception as e:
            print(f"  {name} 失敗", e, flush=True)
            v = None
        v = keep(name, v)
        print(f"市場檔 {name}：{(v or {}).get('day') or (v or {}).get('nl')} {os.path.getsize(f'out/{name}.json') // 1024 if v else 0} KB", flush=True)

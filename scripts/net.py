"""共用的下載工具。
櫃買中心網站收盤後常常連不上（HTTP 520／525、傳到一半斷線），而且是隨機的：同一個網址馬上再試常常就成功。
所以對櫃買中心「多試幾次、間隔短」；如果整個站真的掛了，後面的請求就不要每個都耗滿次數。"""
import json, os, time, urllib.request

UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36"
_down = 0.0     # 櫃買中心連續試光次數的時間；5 分鐘內先用少量次數


def raw(url, tries=3, timeout=60, wait=10):
    global _down
    tpex = "tpex.org.tw" in url
    if tpex:
        if time.time() - _down > 300:
            tries = max(tries, 6)
        wait = 0
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, */*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                b = r.read()
            if tpex:
                _down = 0.0
            return b
        except Exception as e:
            print("  retry", i + 1, url[-70:], e, flush=True)
            if i + 1 < tries:
                time.sleep(4 + 2 * i if tpex else wait * (i + 1))
    if tpex:
        _down = time.time()
    return None


def getj(url, tries=3, timeout=60, wait=10):
    b = raw(url, tries, timeout, wait)
    try:
        return json.loads(b.decode("utf-8")) if b is not None else None
    except Exception:
        return None


def last(name, val):
    """抓到就存起來；沒抓到（None 或空的）就用上一次成功的"""
    p = f"cache/last_{name}.json"
    if val:
        os.makedirs("cache", exist_ok=True)
        json.dump(val, open(p, "w", encoding="utf-8"), ensure_ascii=False)
        return val
    if os.path.exists(p):
        print(f"  {name} 抓不到，沿用上一次的資料", flush=True)
        return json.load(open(p, encoding="utf-8"))
    return val

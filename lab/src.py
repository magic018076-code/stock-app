import json,time,urllib.request as U
H={"User-Agent":"Mozilla/5.0 (Linux; Android 14) Chrome/130 Mobile"}
def g(u):
    for _ in range(2):
        try: return U.urlopen(U.Request(u,headers=H),timeout=12).read().decode("utf8","replace")
        except Exception as e: r="ERR "+str(e)[:90]
    return r
f=lambda s:time.strftime("%m/%d %H:%M:%S",time.gmtime(s+28800))
print("Q 現在",f(time.time()))
b=g("https://ws.api.cnyes.com/ws/api/v1/quote/quotes/TWS:TSE01:INDEX,TWS:2330:STOCK,TWS:2317:STOCK,TWF:TXF:FUTURES")
try: print("Q 鉅亨",[(m.get("0"),m.get("6"),f(m.get("200007") or 0)) for m in json.loads(b)["data"]])
except Exception: print("Q 鉅亨",b[:200])
b=g("https://mis.twse.com.tw/stock/api/getStockInfo.jsp?json=1&delay=0&ex_ch=tse_t00.tw|tse_2330.tw")
try: j=json.loads(b); print("Q 證交所",[(m.get("c"),m.get("d"),m.get("t"),m.get("z")) for m in j["msgArray"]],j.get("queryTime",{}).get("sysDate"))
except Exception: print("Q 證交所",b[:200])
b=g("https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule")
try: print("Q 休市表",[x for x in json.loads(b) if str(x.get("Date","")).endswith(("1224","1225","1226","1228","0101"))])
except Exception: print("Q 休市表",b[:200])

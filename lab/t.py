import sys, os, json
sys.path.insert(0, "scripts")
import build_lowbase as bl, build_fund as bf, build_margin as bm, build_mkt
h = bl.load_hist(); D = sorted(h["days"])
f, _, _ = bf.run(D); build_mkt.run(D)
i, m = bf.load(bf.INSTI, {}), bf.load(bm.MARGIN, {})
print("Q 近60天不完整", [(d, len(i.get(d, []))) for d in D[-60:] if len(i.get(d, [])) < 1100], [(d, len(m.get(d, []))) for d in D[-60:] if len(m.get(d, [])) < 1100])
print("Q 2014/12起法人不完整", [(d, len(i.get(d, []))) for d in D if d > "2014-12-01" and len(i.get(d, [])) < 1100])
for d in ("2026-12-04", "2026-12-09"): print("Q", d, len(m[d]), sum(v[0] for v in m[d].values()))
for d in ("2026-12-11", "2026-12-15"): print("Q", d, len(i[d]), i[d].get("2330"))
print("Q 2330", f["s"]["2330"]); print("Q flows", open("out/flows.json").read())

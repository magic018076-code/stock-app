/*
  App 功能總檢查（在 GitHub Actions 上用真實網路跑）
  用無頭 Chrome 打開 www/，逐一點過每個功能，記錄：
  - 每個步驟是否正常（有沒有出現資料）
  - 程式錯誤（JavaScript error）
  - 每個資料來源的連線結果
  - 每一頁的截圖
  輸出到 check-out/：report.md、report.json、*.png
*/
const { chromium } = require("playwright");
const http = require("http");
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "www");
const OUT = path.join(__dirname, "..", "check-out");
fs.mkdirSync(OUT, { recursive: true });

const MIME = { ".html": "text/html; charset=utf-8", ".json": "application/json", ".js": "text/javascript" };
const server = http.createServer((req, res) => {
  const f = path.join(ROOT, decodeURIComponent(req.url.split("?")[0]).replace(/^\/+/, "") || "index.html");
  if (!f.startsWith(ROOT) || !fs.existsSync(f)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "Content-Type": MIME[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});

const steps = [], jsErr = [], net = {};
let shotN = 0;
function rec(name, ok, detail = "") { steps.push({ name, ok, detail }); console.log(ok ? "✅" : "❌", name, detail); }

(async () => {
  await new Promise(r => server.listen(8799, r));
  const browser = await chromium.launch({ args: ["--disable-web-security", "--disable-site-isolation-trials"] });
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, locale: "zh-TW", timezoneId: "Asia/Taipei" });
  const p = await ctx.newPage();
  p.on("pageerror", e => jsErr.push(e.message));
  p.on("console", m => { if (m.type() === "error" && !/Failed to load resource|net::ERR/.test(m.text())) jsErr.push("console: " + m.text().slice(0, 200)); });
  p.on("requestfinished", async rq => {
    const u = new URL(rq.url()); if (u.hostname === "localhost") return;
    const r = await rq.response(); const k = u.hostname + u.pathname.replace(/\d{4,}/g, "N");
    (net[k] = net[k] || { ok: 0, bad: 0, last: "" }); if (r && r.ok()) net[k].ok++; else { net[k].bad++; net[k].last = "HTTP " + (r ? r.status() : "?"); }
  });
  p.on("requestfailed", rq => {
    const u = new URL(rq.url()); if (u.hostname === "localhost") return;
    const k = u.hostname + u.pathname.replace(/\d{4,}/g, "N");
    (net[k] = net[k] || { ok: 0, bad: 0, last: "" }); net[k].bad++; net[k].last = rq.failure() ? rq.failure().errorText : "failed";
  });

  const shot = async name => { const f = `${String(++shotN).padStart(2, "0")}-${name}.png`; await p.screenshot({ path: path.join(OUT, f) }); return f; };
  const wait = ms => p.waitForTimeout(ms);
  const txt = sel => p.$eval(sel, e => e.innerText).catch(() => "");
  const kbars = () => p.evaluate(() => [...document.querySelectorAll("#kc path[fill^=var]:not([opacity])")].reduce((a, e) => a + e.getAttribute("d").split("M").length - 1, 0));   // 同色 K 棒合成一條路徑，一個 M 就是一根
  const count = sel => p.$$eval(sel, e => e.length).catch(() => 0);
  const back = async () => { await p.click("#ovBack").catch(() => {}); await wait(400); };
  const home = async () => { await p.click("nav button[data-t=more]");   // 其他功能都收在「更多」
    await wait(500); };
  const step = async (name, fn) => { try { await fn(); } catch (e) { rec(name, false, "例外：" + e.message.split("\n")[0]); await shot("err-" + name).catch(() => {}); } };

  // 1. 介面自動更新載入器
  await step("介面自動更新（OTA）", async () => {
    await p.goto("http://localhost:8799/index.html"); await wait(9000);
    const v = await p.evaluate(() => [window.__OTA_V, window.__otaReady, window.__appOK]);
    const remote = JSON.parse(fs.readFileSync(path.join(ROOT, "ota.json"))).v;
    rec("介面自動更新（OTA）", v[2] === true, `App 啟動=${v[2]}，內建介面 v${remote}，GitHub 上的版本檢查=${v[1] ? "有新版 v" + v[1] : "已是最新"}`);
  });

  await p.goto("http://localhost:8799/app.html"); await wait(12000);

  await step("首頁", async () => {
    // 連線速度：重新打開，量主畫面多久出現
    const t0 = Date.now(); await p.reload({ waitUntil: "commit" }); await p.waitForSelector(".lc.sg", { timeout: 20000 }); const warm = Date.now() - t0;
    await p.evaluate(() => { for (const k of Object.keys(localStorage)) if (/^(c_|rtSnap|kf_)/.test(k)) localStorage.removeItem(k); });
    const t1 = Date.now(); await p.reload({ waitUntil: "commit" }); await p.waitForSelector(".lc.sg", { timeout: 20000 }); const cold = Date.now() - t1;
    rec("速度：推薦名單出現", warm < 1500 && cold < 5000, `再次打開 ${warm} 毫秒，第一次打開 ${cold} 毫秒`); await wait(6000);
    rec("打開就是建議買進", (await p.evaluate(() => tab)) === "suggest", "");
    const m = await p.$$eval(".mstrip b", e => e.map(x => x.innerText));
    rec("首頁：加權指／櫃買指／台指近", m.filter(x => x !== "—").length === 3, m.join("、"));
    const nav = await p.$$eval("nav button", e => e.map(x => x.innerText.trim())); rec("底部選單", nav.length === 4, nav.join("｜"));
    await shot("首頁"); await home();
    const tiles = await count(".mgrid [data-tile]"); rec("更多：功能按鈕", tiles === 16, tiles + " 個");
  });

  await step("指數行情", async () => {
    await p.click(".mgrid [data-tile=index]"); await wait(2500);
    const rows = await p.$$eval(".qr", e => e.map(x => x.innerText.replace(/\s+/g, " ")));
    const empty = rows.filter(r => /—\s*—/.test(r));
    rec("指數行情：指數與國際", rows.length > 10 && empty.length <= 1, `${rows.length} 列，沒資料 ${empty.length} 列 ${empty.join("｜").slice(0, 120)}`);
    const kv = await txt(".kv"); rec("指數行情：市場概況（家數、漲跌、成交值）", !/—/.test(kv.split("\n").slice(0, 8).join("")), kv.replace(/\s+/g, " ").slice(0, 120));
    rec("指數行情：三大法人（市場）", /外資/.test(await txt("#main")) && (await count(".qr")) > 0, "");
    await shot("指數行情"); await home();
  });

  await step("自選報價", async () => {
    await p.click("nav button[data-t=watch]"); await wait(4000);
    const rows = await p.$$eval(".qr", e => e.map(x => x.innerText.replace(/\s+/g, " ")));
    rec("自選報價：報價", rows.length >= 4 && rows.every(r => !/—\s*—\s*—/.test(r)), rows.slice(0, 6).join("｜"));
    rec("自選報價：資料時間", true, (await txt(".foot")).split("\n")[0]);
    await shot("自選報價");
    for (const [k, n] of [["p:vol", "成交量排行"], ["p:up", "漲幅排行"], ["p:down", "跌幅排行"], ["p:otcvol", "上櫃成交量排行"]] ) {
      await p.click("#tbT"); await wait(300); await p.click(`#sheet [data-sel="${k}"]`); await wait(2500);
      const c = await count(".qr[data-code]"); rec("自選報價：" + n, c >= 10, c + " 檔");
    }
    await shot("排行");
    await p.click("#tbT"); await wait(300); await p.click('#sheet [data-sel="g:0"]'); await wait(800);
    await p.click("#tbEdit"); await wait(500); rec("自選報價：編輯清單", (await count("#ovBody .ed")) > 0, (await count("#ovBody .ed")) + " 檔"); await shot("編輯清單"); await back();
  });

  await step("加入自選（搜尋）", async () => {
    await p.evaluate(() => go("add")); await wait(600);   // 底部選單已沒有「新增」，改用搜尋功能
    await p.fill("#sq", "環球晶"); await wait(800);
    const r = await count("#ovBody [data-add], #ovBody [data-code]"); rec("加入自選：搜尋「環球晶」", r > 0, r + " 筆結果");
    await shot("搜尋"); await back();
  });

  for (const [c, n] of [["2330", "台積電（上市）"], ["6488", "環球晶（上櫃）"]]) {
    await step("個股頁 " + n, async () => {
      await p.evaluate(c => openStock(c), c); await wait(9000);
      rec(`個股 ${n}：報價`, /\d/.test(await txt(".big .px")), (await txt(".big")).replace(/\s+/g, " "));
      rec(`個股 ${n}：日K線`, (await kbars()) > 20, (await kbars()) + " 根");
      rec(`個股 ${n}：三大法人`, /外資/.test(await txt("#ovBody")) && !/籌碼\s*讀取中/.test(await txt("#ovBody")), "");
      rec(`個股 ${n}：融資融券`, /融資餘額/.test(await txt("#ovBody")), "");
      rec(`個股 ${n}：五檔`, /五檔報價/.test(await txt("#ovBody")), /五檔報價/.test(await txt("#ovBody")) ? "" : "（休市時可能沒有）");
      rec(`個股 ${n}：公司資料`, /公司資料/.test(await txt("#ovBody")), "");
      await shot("個股-" + c);
      await p.click("#ktab [data-k=w]"); await wait(6000); rec(`個股 ${n}：週K線`, (await kbars()) > 20, (await kbars()) + " 根");
      await p.click("#ktab [data-k=m]"); await wait(12000); rec(`個股 ${n}：月K線`, (await kbars()) > 10, (await kbars()) + " 根");
      await shot("個股月K-" + c);
      await p.click("#ktab [data-k=d]"); await wait(300); await back();
    });
  }

  await step("庫存與提醒", async () => {
    await p.evaluate(() => openStock("2330")); await wait(3000);
    await p.fill("#hQty", "1000"); await p.fill("#hCost", "1000"); await p.click("#hSave"); await wait(400);
    await p.fill("#aPx", "99999"); await p.click("#aUp"); await wait(400); await back(); await home();
    await p.click(".mgrid [data-tile=holds]"); await wait(1500);
    rec("庫存損益", (await count(".qr[data-code]")) === 1 && /\d/.test(await txt(".hsum")), (await txt(".hsum")).replace(/\s+/g, " "));
    await shot("庫存損益"); await home();
    await p.click(".mgrid [data-tile=alerts]"); await wait(600);
    rec("價格提醒", /99999/.test(await txt("#ovBody")), ""); await shot("價格提醒"); await back();
  });

  await step("建議買進", async () => {
    await p.evaluate(() => go("suggest")); await wait(4000);
    let m = await txt("#main");
    await p.$$eval("#main details.btbox", e => e.forEach(x => x.open = true)); m = await txt("#main");
    rec("建議買進：大盤燈號", /買/.test(await txt(".vd h2")) && (await count(".inds div")) === 9 && !/—/.test(await txt(".inds")), (await txt(".vd h2")) + "｜" + (await txt(".inds")).replace(/\s+/g, " "));
    rec("建議買進：急跌警示", /急跌警示/.test(m), (m.match(/大盤急跌警示[^\n]{0,40}/) || [""])[0]);
    for (const [k, n] of [["新台幣", "匯率卡片"], ["美股", "美股卡片"], ["外資台指期", "外資期貨卡片"]]) rec("建議買進：" + n, m.includes(k), (m.match(new RegExp(k + "[^\\n]{0,50}")) || [""])[0]);
    for (const v of ["s", "b"]) { await p.click(`[data-sgv=${v}]`); await wait(400); const c = await count(".lc.sg"); rec("建議買進：分級 " + v, c > 0 || /沒有符合/.test(await txt("#main")), c + " 檔"); }
    rec("建議買進：拿掉的兩個框沒有回來", !(await count("#dueBox")) && !(await count("#ruleBox")), "");
    const vq = await p.evaluate(() => ({ n: Object.keys(aiD.v20 || {}).length, tr: isTrading(), box: !!document.getElementById("volBox"), hot: Object.keys(sugOd).map(c => [c, volX(c)]).filter(z => z[1]).slice(0, 5).map(z => z[0] + " " + z[1].x.toFixed(1) + (z[1].sure ? "" : "估")) }));
    rec("建議買進：盤中爆量警示", vq.n > 800 && vq.tr === vq.box, JSON.stringify(vq));
    await p.click("[data-sgv=d]"); await wait(5000);
    const dn = await p.evaluate(() => { const D = downList(); return { day: D.day, n: D.n, d: D.L.length, bad: D.L.filter(a => !(a.pct < 0) || !a.why.length).length, wide: (aiD.wide || []).length, rows: document.querySelectorAll(".dnr").length }; });
    rec("建議買進：今日跌、有寫原因", dn.n > 30 && !dn.bad && (!dn.d || /今天跌/.test(await txt("#main"))), JSON.stringify(dn));
    await p.click("[data-sgv=s]"); await wait(300);
    const mini = await txt(".lc.sg"); rec("建議買進：精簡清單", (await count(".lc.sg.mini")) > 0 && /高於不追/.test(await txt("#main .mh:not(.sl)")) && (await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth)), mini.replace(/\s+/g, " ").slice(0, 80));
    const bad = await p.evaluate(() => sugList().s.filter(([x, v]) => { const d = String((rt[x.c] || {}).d || "").replace(/\D/g, ""); if (d > aiD.date.replace(/\D/g, "")) return false; return Math.abs(v.nc - Math.min(rTick(x.nc), rTick(x.px * 1.1))) > 1e-6; }).map(([x]) => x.n)); rec("建議買進：掛單價沒有用到昨天的漲停價", !bad.length, bad.join("、"));
    await p.click("[data-sgm]"); await wait(400);
    const card = await txt(".lc.sg"); rec("建議買進：卡片有停損／目標", /停損/.test(card) && /本益比/.test(card), card.replace(/\s+/g, " ").slice(0, 120));
    rec("建議買進：不顯示資金格子", !(await count("#main [data-cap]")) && !/萬資金買/.test(card), "");
    rec("建議買進：說明與回測", (await count("details.btbox table tr")) > 5, (await count("details.btbox table tr")) + " 列");
    await shot("建議買進");
    await p.click("[data-sgm]"); await wait(300);
    if (await count(".lc.sg")) { await p.click(".lc.sg"); await wait(6000); rec("建議買進：點進個股", /\d/.test(await txt(".big .px")), await txt("#ovT")); const kb = (await txt("#keyBox")).replace(/\s+/g, " "); rec("個股頁：最上面有重點", /第 \d+ 名|先不買|不追/.test(kb) && /停損/.test(kb) && /公司/.test(kb) && !/NaN|undefined/.test(kb), kb); await back(); }
  });

  await step("即將突破", async () => {
    await p.evaluate(() => go("rise")); await wait(3000);
    for (const v of ["today", "near", "recent"]) { await p.click(`[data-rsv=${v}]`); await wait(400); rec("即將突破：" + v, !/讀取中/.test(await txt("#main")), (await txt(".seg")).replace(/\s+/g, " ")); }
    await shot("即將突破");
  });

  await step("數據精選", async () => {
    await p.evaluate(() => go("ai")); await wait(3000);
    rec("數據精選", (await count("#main .lc")) > 0, (await count("#main .lc")) + " 檔"); await shot("數據精選");
  });

  await step("葛蘭碧八大法則", async () => {
    await home(); await p.click(".mgrid [data-tile=gran]"); await wait(2500);
    for (let i = 1; i <= 8; i++) { await p.click(`#ovBody [data-grn="${i}"]`); await wait(250); const t = await txt("#ovBody"); rec(`葛蘭碧 ${i}`, /20 年筆數/.test(t) && !/讀取中/.test(t), (t.match(/今天符合[^\n]*/) || [""])[0]); }
    await shot("葛蘭碧"); await back();
    await p.evaluate(() => openStock("2330")); await wait(7000);
    rec("個股頁：葛蘭碧訊號", /葛蘭碧八大法則/.test(await txt("#ovBody")), ((await txt("#ovBody")).match(/葛蘭碧八大法則[^]{0,80}/) || [""])[0].replace(/\s+/g, " "));
    await back();
  });

  await step("國際金融", async () => {
    for (const [k, n] of [["us", "美股指數"], ["usstk", "美股個股"], ["day", "台指期日盤"], ["night", "台指期夜盤"]]) {
      await p.evaluate(k => { iSel = k; go("intl") }, k); await wait(4000);
      const rows = await p.$$eval(".qr", e => e.map(x => x.innerText.replace(/\s+/g, " ")));
      rec("國際金融：" + n, rows.length > 0 && !/讀取中/.test(await txt("#main")), `${rows.length} 列 ${rows.slice(0, 3).join("｜")}`);
      await shot("國際-" + k);
    }
    await home();
  });

  for (const [k, n, sel, min] of [["ind", "類股報價", "#ovBody [data-indsel]", 10], ["news", "財經新聞", "#ovBody .news", 5], ["mops", "重大訊息", "#ovBody .news", 5], ["newlist", "新上市櫃", "#ovBody .ed", 10], ["otchist", "上櫃家數", "#ovBody .li, #ovBody .qr, #ovBody div", 1], ["settings", "設定", "#ovBody .li", 3]]) {
    await step(n, async () => {
      await p.click(`.mgrid [data-tile=${k}]`); await wait(3500);
      const c = await count(sel); rec(n, c >= min, c + " 筆");
      if (k === "ind" && c) { await p.click("#ovBody [data-indsel]"); await wait(4000); rec("類股報價：點進產業", (await count("#ovBody .qr")) > 0, (await count("#ovBody .qr")) + " 檔"); await shot("類股內容"); await back(); }
      await shot(n); await back(); await home();
    });
  }

  await step("檢查更新（APK）", async () => {
    await p.click("#checkUpd"); await wait(4000);
    const v = await p.evaluate(() => remoteVer); rec("檢查更新（APK）", !!(v && v.versionCode), JSON.stringify(v));
  });

  await step("資料狀態", async () => {
    await p.click(".mgrid [data-tile=status]"); await wait(25000);   // 打開這頁才會檢查全部來源
    const rows = await p.$$eval("#ovBody .li", e => e.map(x => x.innerText.replace(/\s+/g, " ")));
    for (const r of rows) rec("資料來源：" + r.replace(/[✅⚠️].*$/u, "").trim(), /✅/.test(r), r.replace(/^.*?([✅⚠️])/u, "$1"));
    await shot("資料狀態"); await back();
  });

  // 大量打開個股頁：上市、上櫃、ETF、低檔股，各抽樣，記錄哪幾檔出錯
  await step("個股頁大量測試", async () => {
    const codes = await p.evaluate(() => {
      const all = Object.keys(daily.rows || {}), pick = (a, n) => a.filter((_, i) => i % Math.max(1, Math.floor(a.length / n)) === 0).slice(0, n);
      const L = all.filter(c => /^\d{4}$/.test(c) && daily.rows[c][1] === "上市"), O = all.filter(c => /^\d{4}$/.test(c) && daily.rows[c][1] === "上櫃"), E = all.filter(c => /^00/.test(c));
      const B = (aiD && aiD.items || []).map(x => x.c);
      return [...new Set([...pick(L, 60), ...pick(O, 60), ...pick(E, 30), ...pick(B, 30)])];
    });
    const bad = [];
    for (const c of codes) {
      const before = jsErr.length;
      await p.evaluate(c => { window.__lastErr = ""; openStock(c) }, c); await wait(1800);
      const r = await p.evaluate(() => ({ e: window.__lastErr, t: document.getElementById("ovBody").innerText.length, px: (document.querySelector(".big .px") || {}).innerText || "", k: [...document.querySelectorAll("#kc path[fill^=var]:not([opacity])")].reduce((a, e) => a + e.getAttribute("d").split("M").length - 1, 0) }));
      const je = jsErr.slice(before).join(" / ");
      if (r.e || je || r.t < 200 || !/\d/.test(r.px)) bad.push(`${c}（${r.e || je || (r.t < 200 ? "畫面太少" : "沒有價格")}）`);
      await p.evaluate(() => closeOv());
    }
    rec("個股頁大量測試", bad.length === 0, `測 ${codes.length} 檔，有問題 ${bad.length} 檔：${bad.slice(0, 25).join("、")}`);
    fs.writeFileSync(path.join(OUT, "stock-sweep.txt"), bad.join("\n"));
  });

  await browser.close(); server.close();

  // 報告
  const bad = steps.filter(s => !s.ok);
  let md = `# App 功能檢查報告\n\n檢查時間：${new Date(Date.now() + 8 * 3600e3).toISOString().slice(0, 16).replace("T", " ")}（台灣時間）\n\n`;
  md += `**結果：${steps.length - bad.length} 項正常、${bad.length} 項有問題、程式錯誤 ${jsErr.length} 個**\n\n## 各項功能\n\n| 狀態 | 項目 | 說明 |\n|---|---|---|\n`;
  md += steps.map(s => `| ${s.ok ? "✅" : "❌"} | ${s.name} | ${String(s.detail).replace(/\|/g, "／").slice(0, 160)} |`).join("\n");
  md += `\n\n## 資料來源連線\n\n| 網址 | 成功 | 失敗 | 最後錯誤 |\n|---|---|---|---|\n` + Object.entries(net).sort().map(([k, v]) => `| ${k} | ${v.ok} | ${v.bad} | ${v.last} |`).join("\n");
  md += `\n\n## 程式錯誤\n\n` + (jsErr.length ? jsErr.map(e => "- " + e).join("\n") : "沒有") + "\n";
  fs.writeFileSync(path.join(OUT, "report.md"), md);
  fs.writeFileSync(path.join(OUT, "report.json"), JSON.stringify({ steps, net, jsErr }, null, 1));
  console.log(md);
})().catch(e => { console.error(e); process.exit(1); });

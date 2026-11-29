// Headless Chrome over the DevTools protocol, with no npm dependencies (Node 22+ has WebSocket built in;
// on Node 18-21 run with --experimental-websocket).
// It can serve a local build in place of the live upload files, so a change is checked on the real store
// before anything is uploaded.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { chromePath } from "./config.mjs";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export async function launch({ width = 390, height = 844, local = null, name = null } = {}) {
  if (typeof WebSocket === "undefined") { console.error("This needs Node 22 or newer (or Node 18-21 with --experimental-websocket)."); process.exit(2); }
  const port = 9300 + Math.floor(Math.random() * 600);
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "eo-theme-"));
  const proc = spawn(chromePath(), ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, `--window-size=${width},${height}`, "--hide-scrollbars", "about:blank"], { stdio: "ignore" });
  let ws;
  for (let i = 0; i < 60 && !ws; i++) {
    try { const t = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); const p = t.find((x) => x.type === "page"); if (p) ws = p.webSocketDebuggerUrl; } catch {}
    if (!ws) await sleep(250);
  }
  if (!ws) { proc.kill(); throw new Error("Chrome did not start"); }
  const sock = new WebSocket(ws);
  await new Promise((r, j) => { sock.onopen = r; sock.onerror = j; });
  let id = 0; const pend = new Map(); const logs = [];
  const send = (method, params = {}) => new Promise((r) => { const i = ++id; pend.set(i, r); sock.send(JSON.stringify({ id: i, method, params })); });
  // local build swap: any upload file whose name ends with <name>.css / <name>.js
  const re = name ? new RegExp(`files\\.easy-orders\\.net/.*${name}\\.(css|js)(\\?|$)`) : null;
  sock.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id && pend.has(d.id)) { pend.get(d.id)(d); pend.delete(d.id); return; }
    if (d.method === "Runtime.exceptionThrown") logs.push("error: " + (d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text).split("\n")[0]);
    if (d.method === "Runtime.consoleAPICalled" && /warn|error/.test(d.params.type)) logs.push(d.params.type + ": " + d.params.args.map((a) => a.value ?? a.description ?? "").join(" ").slice(0, 200));
    if (d.method === "Fetch.requestPaused") {
      const u = d.params.request.url, m2 = re && u.match(re);
      if (local && m2) {
        const file = path.join(local, `${name}.${m2[1]}`);
        send("Fetch.fulfillRequest", { requestId: d.params.requestId, responseCode: 200, responseHeaders: [{ name: "Content-Type", value: m2[1] === "css" ? "text/css" : "text/javascript" }, { name: "Cache-Control", value: "no-store" }], body: fs.readFileSync(file).toString("base64") });
      } else send("Fetch.continueRequest", { requestId: d.params.requestId });
    }
  };
  const mobile = width < 800;
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile });
  if (mobile) await send("Emulation.setUserAgentOverride", { userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1" });
  if (local) await send("Fetch.enable", { patterns: [{ urlPattern: "*files.easy-orders.net*" }] });
  await send("Page.enable"); await send("Network.enable"); await send("Runtime.enable");

  return {
    logs,
    async lang(store, value) { await send("Network.setCookie", { name: "lang", value, url: store }); },
    async go(url, wait = 8000) { logs.length = 0; await send("Page.navigate", { url }); await sleep(wait); },
    async eval(expression) {
      const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
      if (r.result.exceptionDetails) throw new Error(r.result.exceptionDetails.exception?.description || "evaluation failed");
      return r.result.result.value;
    },
    async scrollThrough() { await this.eval("(async()=>{for(let y=0;y<document.documentElement.scrollHeight;y+=600){scrollTo(0,y);await new Promise(r=>setTimeout(r,100))}scrollTo(0,0)})()"); await sleep(900); },
    async shot(file, full = false) {
      let clip;
      if (full) { const [w, h] = JSON.parse(await this.eval("JSON.stringify([innerWidth,Math.min(document.documentElement.scrollHeight,12000)])")); clip = { x: 0, y: 0, width: w, height: h, scale: 1 }; }
      const r = await send("Page.captureScreenshot", { format: file.endsWith(".png") ? "png" : "jpeg", quality: 70, captureBeyondViewport: full, ...(clip ? { clip } : {}) });
      fs.writeFileSync(file, Buffer.from(r.result.data, "base64"));
      return file;
    },
    async close() { sock.close(); proc.kill(); try { fs.rmSync(profile, { recursive: true, force: true }); } catch {} }
  };
}
export { sleep };

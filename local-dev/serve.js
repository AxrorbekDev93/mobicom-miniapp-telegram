// Local dev server: serves ../frontend, proxies backend paths to Django,
// and rewrites the hardcoded production origin so nothing hits production.
// Usage: node local-dev/serve.js   (PORT=5173, BACKEND=http://127.0.0.1:8000)
const http = require("http");
const fs = require("fs");
const path = require("path");

const PORT = Number(process.env.PORT || 5173);
const BACKEND = new URL(process.env.BACKEND || "http://127.0.0.1:8000");
const ROOT = path.resolve(process.env.FRONTEND_DIR || path.join(__dirname, "..", "frontend"));
const PROD_ORIGIN = /https:\/\/(www\.)?mobicomloyalty\.uz/g;
const PROXY_PREFIXES = ["/api/", "/admin", "/static/", "/media/", "/catalog/", "/crm/", "/assortment/"];

const TYPES = {
  ".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
  ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".ttf": "font/ttf",
  ".json": "application/json", ".ico": "image/x-icon",
};

function proxy(req, res) {
  const upstream = http.request(
    { host: BACKEND.hostname, port: BACKEND.port, method: req.method, path: req.url,
      headers: { ...req.headers } }, // keep original Host so Django builds same-origin URLs
    (up) => { res.writeHead(up.statusCode, up.headers); up.pipe(res); }
  );
  upstream.on("error", (e) => {
    if (res.headersSent) return res.destroy(); // backend dropped mid-response (e.g. restart)
    res.writeHead(502); res.end(`Backend unavailable: ${e.message}`);
  });
  req.pipe(upstream);
}

// --- Local Telegram WebApp emulation -------------------------------------
// Signs initData with the fake local TELEGRAM_BOT_TOKEN from backend/.env,
// exactly like Telegram does, for the local test customer (telegram_id 100000001).
const crypto = require("crypto");
const DEV_TG_USER = { id: Number(process.env.DEV_TG_ID || 100000001), first_name: "Local", last_name: "Dev", language_code: "uz" };

function readBotToken() {
  const env = path.resolve(process.env.ENV_FILE || path.join(__dirname, "..", "backend", ".env"));
  const m = fs.existsSync(env) && fs.readFileSync(env, "utf8").match(/^TELEGRAM_BOT_TOKEN=(.+)$/m);
  return m ? m[1].trim() : "";
}

function signedInitData() {
  const token = readBotToken();
  if (!token) return "";
  const fields = { auth_date: String(Math.floor(Date.now() / 1000)), query_id: "local-dev", user: JSON.stringify(DEV_TG_USER) };
  const check = Object.keys(fields).sort().map((k) => `${k}=${fields[k]}`).join("\n");
  const secret = crypto.createHmac("sha256", "WebAppData").update(token).digest();
  const hash = crypto.createHmac("sha256", secret).update(check).digest("hex");
  return new URLSearchParams({ ...fields, hash }).toString();
}

function telegramStub() {
  const initData = signedInitData();
  const unsafe = { user: DEV_TG_USER, auth_date: Math.floor(Date.now() / 1000), query_id: "local-dev" };
  return `<script>(function(){var noop=function(){};
var btn=function(){return new Proxy({isVisible:false,isActive:true,text:""},{get:function(t,k){return k in t?t[k]:function(){return p}}})};var p;
var base={initData:${JSON.stringify(initData)},initDataUnsafe:${JSON.stringify(unsafe)},platform:"tdesktop",version:"8.0",colorScheme:"light",
themeParams:{},isExpanded:true,viewportHeight:window.innerHeight,viewportStableHeight:window.innerHeight,safeAreaInset:{top:0,bottom:0,left:0,right:0},
contentSafeAreaInset:{top:0,bottom:0,left:0,right:0},MainButton:btn(),SecondaryButton:btn(),BackButton:btn(),SettingsButton:btn(),
HapticFeedback:{impactOccurred:noop,notificationOccurred:noop,selectionChanged:noop},CloudStorage:{getItem:function(k,c){c&&c(null,"")},setItem:function(k,v,c){c&&c(null,true)},removeItem:function(k,c){c&&c(null,true)},getKeys:function(c){c&&c(null,[])}},
openLink:function(u){window.open(u,"_blank")},openTelegramLink:function(u){window.open(u,"_blank")}};
p=new Proxy(base,{get:function(t,k){return k in t?t[k]:noop}});
window.Telegram={WebApp:p};console.info("[local-dev] Telegram WebApp emulated, user",${DEV_TG_USER.id});})();</script>`;
}

// Requests from 127.0.0.1/localhost are local dev (emulated Telegram). Anything else arrives
// through the public tunnel from real Telegram: no emulation, https origin, no admin pages.
const isLocal = (req) => /^(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/i.test(req.headers.host || "");
const PUBLIC_BLOCKED = ["/admin", "/catalog/", "/crm/", "/assortment/"];
const originOf = (req) => `${isLocal(req) ? "http" : (req.headers["x-forwarded-proto"] || "https")}://${req.headers.host}`;

function serveStatic(req, res) {
  const urlPath = decodeURIComponent(new URL(req.url, "http://x").pathname);
  let file = path.resolve(ROOT, "." + urlPath);
  if (!file.startsWith(ROOT)) { res.writeHead(403); return res.end(); }
  if (!fs.existsSync(file) || fs.statSync(file).isDirectory()) file = path.join(ROOT, "index.html"); // SPA fallback
  const ext = path.extname(file).toLowerCase();
  const type = TYPES[ext] || "application/octet-stream";
  if ([".html", ".js", ".css"].includes(ext)) {
    let body = fs.readFileSync(file, "utf8").replace(PROD_ORIGIN, originOf(req));
    if (ext === ".html" && isLocal(req)) body = body.replace(/<head([^>]*)>/i, (m) => m + telegramStub());
    res.writeHead(200, { "Content-Type": type, "Cache-Control": "no-store" });
    return res.end(body);
  }
  res.writeHead(200, { "Content-Type": type });
  fs.createReadStream(file).pipe(res);
}

http.createServer((req, res) => {
  if (!isLocal(req) && PUBLIC_BLOCKED.some((p) => req.url.startsWith(p))) { res.writeHead(404); return res.end("Not found"); }
  if (PROXY_PREFIXES.some((p) => req.url.startsWith(p))) return proxy(req, res);
  serveStatic(req, res);
}).listen(PORT, () => console.log(`Frontend: http://127.0.0.1:${PORT}  ->  backend ${BACKEND.origin}`));

// Opens the finished page with whatever prices it holds, checks it still behaves, and takes pictures.
// node tests/look.mjs public pictures
import assert from "node:assert/strict";
import { createReadStream, existsSync, mkdirSync } from "node:fs";
import http from "node:http";
import path from "node:path";
import { chromium } from "playwright-core";

const [root, shots] = process.argv.slice(2).map((p) => path.resolve(p));
mkdirSync(shots, { recursive: true });
const TYPE = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".woff2": "font/woff2" };
const server = http.createServer((q, r) => {
  let f = path.join(root, decodeURIComponent(new URL(q.url, "http://x").pathname));
  if (f.endsWith("/") || f === root) f = path.join(f, "index.html");
  if (!f.startsWith(root) || !existsSync(f)) return r.writeHead(404).end();
  r.writeHead(200, { "Content-Type": TYPE[path.extname(f)] || "application/octet-stream" });
  createReadStream(f).pipe(r);
}).listen(0, "127.0.0.1");
await new Promise((ok) => server.once("listening", ok));
const U = `http://127.0.0.1:${server.address().port}/`;

const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME, args: ["--no-sandbox", "--headless=shell"] } : { channel: "chrome" });
const errors = [];
const open = async (hash, size) => {
  const c = await browser.newContext({ deviceScaleFactor: 1.5, viewport: { width: 1360, height: 900 }, ...size });
  const p = await c.newPage();
  p.on("pageerror", (e) => errors.push(e.message));
  await p.goto(U + hash);
  await p.waitForSelector(".row");
  return p;
};
const settle = async (p, name) => {
  await p.waitForLoadState("networkidle").catch(() => {});
  await p.waitForTimeout(500);
  await p.screenshot({ path: path.join(shots, name) });
};
const lines = async (p, sel) => (await p.innerText(sel)).replace(/\n+/g, " / ");

for (const h of ["eu-pvp-horde", "eu-pvp-alliance", "eu-normal-horde"]) {
  const p = await open(`#${h}/craft`);
  const rows = p.locator("#list .row");
  console.log(`\n${h}: ${await rows.count()} things worth crafting. ${await p.textContent("#fresh")}`);
  for (let i = 0; i < Math.min(12, await rows.count()); i++) console.log("  " + (await rows.nth(i).innerText()).replace(/\n+/g, " / "));
  assert.doesNotMatch(await p.innerText("body"), /\b(false|null|undefined|NaN)\b|\[object/, "a word that shouldn't be on the page");
  await rows.first().click();
  await p.waitForSelector(".head h1");
  if (h === "eu-pvp-horde") {
    await settle(p, "craft.png");
    console.log("DETAIL: " + await lines(p, "#side"));
    const drawn = await p.evaluate(() => [...document.images].map((i) => i.complete && i.naturalWidth > 0));
    console.log(`Pictures: ${drawn.filter(Boolean).length} of ${drawn.length} load`);
  }
  await p.context().close();
}
let p = await open("#eu-pvp-horde/find/2589");
assert.match(await p.textContent(".head h1"), /Linen Cloth/);
await settle(p, "price.png");
assert.doesNotMatch(await p.innerText("body"), /\b(false|null|undefined|NaN)\b|\[object/, "a word that shouldn't be on the page");
console.log("\nLINEN: " + await lines(p, "#side"));
p = await open("#eu-pvp-horde/craft");
for (const spend of ["1000", "100000", "0"]) {
  await p.selectOption('select[aria-label^="What the materials"]', spend);
  const names = await p.locator("#list .row b").allInnerTexts();
  console.log(`Spend ${spend}: ${names.length} shown, first ${names.slice(0, 8).join(", ")}`);
}
p = await open("#eu-pvp-horde/craft", { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "the phone page is too wide");
await settle(p, "phone.png");
assert.deepEqual(errors, []);
console.log("\nThe page works with these prices.");
await browser.close();
server.close();

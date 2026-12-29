import { ORDER, ago, change, money, openHouse, recipesByResult, search, sellPrice, thing, toplist, verdict, worthMaking } from "./sums.js";

const $ = (id) => document.getElementById(id);
const REGION = { eu: "Europe", us: "Americas" };
const RULES = { pvp: "PvP", normal: "Normal", rp: "RP", rppvp: "RP-PvP", hardcore: "Hardcore" };
const SIDE = { H: "Horde", A: "Alliance", B: "Blackwater" };
const TOO_OLD = 28 * 86400;
const SPEND = [[1000, "10 silver"], [10000, "1 gold"], [100000, "10 gold"], [1000000, "100 gold"], [0, "any amount"]]; // in copper, 0 = no limit

const me = { region: "eu", rules: "pvp", side: "H", tab: "craft", item: null, order: "best", prof: "", spend: 10000, rare: false, top: "sold", text: "", make: 1, span: "h", more: false };
let index, items, recipes, house, book, shards = {}, turn = 0;

// ---------- small helpers ----------
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...real(kids));
  return el;
}
const real = (kids) => kids.flat(Infinity).filter((x) => x != null && x !== false);
function s(tag, props) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(props || {})) el.setAttribute(k, v);
  return el;
}
function coin(copper, short = true) {
  const parts = money(copper, short);
  return h("span", { class: "coin" }, parts.map(([n, unit]) => [h("span", null, n.toLocaleString("en")), h("i", { class: unit }, unit)]));
}
function pic(t, size = "") {
  const box = h("span", { class: "pic " + size, "aria-hidden": "true" }, h("span", { class: "q" + t.quality }, t.name[0] || "?"));
  if (t.picture) {
    const img = h("img", { src: index.pictures + t.picture, alt: "", referrerpolicy: "no-referrer", loading: "lazy" });
    img.addEventListener("load", () => img.classList.add("in")); // until then, and if it fails, the letter shows
    box.append(img);
  }
  return box;
}
const amount = (n) => (n >= 10 ? Math.round(n) : n >= 1 ? Math.round(n * 10) / 10 : "less than 1").toLocaleString("en");
const now = () => Date.now() / 1000;
const key = () => `${me.region}-${houseNumber()}`;
function houseNumber(region = me.region, rules = me.rules, side = me.side) {
  const k = Object.keys(index.houses).find((k) => { const x = index.houses[k]; return x.region === region && x.rules === rules && x.side === side; });
  return k && k.split("-")[1];
}
async function read(name) {
  const r = await fetch("data/" + name, { cache: "no-cache" });
  if (!r.ok) throw new Error(name + " " + r.status);
  return r.json();
}

// ---------- remembering ----------
function remember() {
  try { localStorage.setItem("where", JSON.stringify([me.region, me.rules, me.side, me.prof, me.spend])); } catch { /* private window */ }
  const hash = `#${me.region}-${me.rules}-${SIDE[me.side].toLowerCase()}/${me.tab}` + (me.item ? "/" + me.item : "");
  if (location.hash !== hash) history.pushState(null, "", hash);
}
function recall() {
  try {
    const [region, rules, side, prof, spend] = JSON.parse(localStorage.getItem("where")) || [];
    if (REGION[region]) me.region = region;
    if (RULES[rules]) me.rules = rules;
    if (SIDE[side]) me.side = side;
    if (typeof prof === "string") me.prof = prof;
    if (SPEND.some(([v]) => v === spend)) me.spend = spend;
  } catch { /* nothing saved */ }
  fromHash();
}
function fromHash() {
  const m = /^#(eu|us)-(\w+)-(\w+)\/(craft|find)(?:\/(\d+))?$/.exec(location.hash);
  if (!m) return false;
  const side = Object.keys(SIDE).find((k) => SIDE[k].toLowerCase() === m[3]);
  if (!RULES[m[2]] || !side) return false;
  Object.assign(me, { region: m[1], rules: m[2], side, tab: m[4], item: m[5] ? +m[5] : null });
  return true;
}

// ---------- top of the page ----------
function drawWhere() {
  const group = (name, title, options, field) => h("fieldset", { class: "pick" }, h("legend", null, title),
    h("div", { class: "seg" }, options.map(([v, label]) => h("label", null,
      h("input", { type: "radio", name, value: v, checked: me[field] === v, onchange: () => { me[field] = v; me.make = 1; pickHouse(); } }), h("span", null, label)))));
  const has = (f) => (v) => Object.values(index.houses).some((x) => x[f] === v[0]);
  $("where").replaceChildren(
    group("region", "Region", Object.entries(REGION).filter(has("region")), "region"),
    group("rules", "Realm type", Object.entries(RULES).filter(has("rules")), "rules"),
    group("side", "Side", Object.entries(SIDE).filter(has("side")), "side"));
}
function drawTabs() {
  $("tabs").replaceChildren(...[["craft", "Worth crafting"], ["find", "Find a price"]].map(([id, label]) =>
    h("button", { type: "button", "aria-current": String(me.tab === id), onclick: () => { me.tab = id; me.more = false; draw(); remember(); } }, label)));
}
function drawFresh() {
  const el = $("fresh"), at = house && house.at;
  if (!at) return;
  const age = now() - at;
  el.className = "fresh" + (age > 86400 ? " off" : age > 3 * 3600 ? " late" : "");
  el.textContent = "Prices from " + ago(age) + (age > 3 * 3600 ? ". The next update is late." : "");
  el.title = new Date(at * 1000).toLocaleString();
}

// ---------- lists ----------
function row(t, small, end, sub) {
  return h("button", { type: "button", class: "row", "aria-current": String(me.item === t.id), onclick: () => choose(t.id) },
    pic(t), h("span", null, h("b", { class: "q" + t.quality }, t.name), h("small", null, small)), h("span", { class: "end" }, end, sub && h("small", null, sub)));
}
const empty = (title, text) => h("div", { class: "empty" }, h("b", null, title), text);
const chip = (label, on, go) => h("button", { type: "button", class: "chip", "aria-pressed": String(on), onclick: go }, label);
const soldText = (r) => (r.sold == null ? "Sales not known yet" : r.sold < 1 ? "Hardly ever sells" : `About ${amount(r.sold)} sold a day`);

function drawCraft() {
  const all = house.worth, profs = [...new Set(recipes.map((r) => r.p))].sort();
  if (me.prof && !profs.includes(me.prof)) me.prof = "";
  const mine = all.filter((x) => (!me.prof || x.recipe.p === me.prof) && (!me.spend || x.cost <= me.spend)), rare = mine.filter((x) => x.rare);
  const shown = mine.filter((x) => me.rare || !x.rare).sort(ORDER[me.order]);
  const part = me.more ? shown : shown.slice(0, 40);
  const select = h("select", { class: "chip", "aria-label": "Profession", onchange: (e) => { me.prof = e.target.value; me.more = false; draw(); remember(); } },
    h("option", { value: "" }, "All professions"), profs.map((p) => h("option", { value: p, selected: p === me.prof }, p)));
  const spend = h("select", { class: "chip", "aria-label": "What the materials may cost", onchange: (e) => { me.spend = +e.target.value; me.more = false; draw(); remember(); } },
    SPEND.map(([v, label]) => h("option", { value: v, selected: v === me.spend }, v ? "I can spend " + label : "I can spend any amount")));
  const order = (id, label) => chip(label, me.order === id, () => { me.order = id; draw(); });
  $("list").replaceChildren(
    h("div", { class: "tools" }, h("p", { class: "hint" }, "Things that sell for more than their materials cost. The green number is what you'd keep for one."),
      select, spend, order("best", "Best picks"), order("profit", "Most profit"), order("cheap", "Cheapest to try"),
      rare.length > 0 && chip(`Show ${rare.length} risky`, me.rare, () => { me.rare = !me.rare; draw(); })),
    part.length ? h("div", { class: "rows" }, part.map((x) => row(thing(house, x.id), `${x.recipe.p}. ${soldText(x.row)}`,
      h("span", { class: "up" }, "+", coin(x.keep)), ["costs ", coin(x.cost)])),
    shown.length > part.length && h("button", { type: "button", class: "more", onclick: () => { me.more = true; draw(); } }, `Show all ${shown.length}`))
      : empty("Nothing worth making right now", me.spend ? "Try another profession or a bigger amount to spend." : me.prof ? "Try another profession, or look again in an hour." : "Look again in an hour, prices move all day."));
}

function drawFind() {
  const input = h("input", { class: "find", type: "search", placeholder: "Type a name, like Linen Cloth", "aria-label": "Find a thing by name", value: me.text, autocomplete: "off", spellcheck: "false" });
  const chips = h("div", { class: "tools" }), rows = h("div", { class: "rows" });
  const fill = () => {
    const typed = me.text.trim();
    const list = typed ? search(house, typed) : toplist(house, me.top);
    chips.hidden = !!typed;
    chips.replaceChildren(...[["sold", [...house.map.values()].some((r) => r.sold) ? "Sells the most" : "Most for sale"], ["up", "Price went up"], ["down", "Price went down"]].map(([id, label]) =>
      chip(label, me.top === id, () => { me.top = id; fill(); })));
    rows.scrollTop = 0;
    if (!list.length) {
      rows.replaceChildren(typed ? empty("Nothing by that name", "Check the spelling, or type only a part of the name.")
        : empty("Nothing to show yet", "This list needs prices from a whole day before it can compare."));
      return;
    }
    rows.replaceChildren(...list.map((r) => {
      const c = change(r);
      return row(thing(house, r.id), r.usual ? soldText(r) : "Nobody sells it right now", r.usual ? coin(r.usual) : "", c != null && r.usual && Math.abs(c) >= 1
        ? h("span", { class: c > 0 ? "up" : "down" }, `${c > 0 ? "up" : "down"} ${Math.abs(c)}% in a day`) : null);
    }));
  };
  input.addEventListener("input", () => { me.text = input.value; fill(); });
  $("list").replaceChildren(h("div", { class: "tools" }, input), chips, rows);
  fill();
}

// ---------- one thing ----------
const FROM = { trainer: "Your profession trainer teaches it.", shop: "A shop sells the recipe.", "other players": "The recipe drops from enemies, so look for it in the auction house." };

function drawSide() {
  const el = $("side");
  document.body.classList.toggle("open", !!me.item);
  if (!me.item) {
    el.replaceChildren(empty("Pick something from the list", "You'll see its price, how it changed, and what you need to make it."));
    return;
  }
  const t = thing(house, me.item), r = house.map.get(me.item), craft = house.worth.find((x) => x.id === me.item);
  const out = [h("button", { type: "button", class: "back", onclick: () => choose(null) }, "Back to the list"),
    h("div", { class: "head" }, pic(t, "big"), h("div", null, h("h1", { class: "q" + t.quality }, t.name), h("p", null, [craft && craft.recipe.p, SIDE[me.side] + " auction house"].filter(Boolean).join(", "))))];
  if (craft && me.tab === "craft") out.push(...craftCard(craft));
  else out.push(...priceCard(t, r));
  const chart = h("div");
  out.push(chart);
  if (r) drawHistory(chart, me.item);
  if (!(craft && me.tab === "craft")) out.push(...howToMake(t));
  out.push(...usedIn(t));
  if (t.olderName) out.push(h("p", { class: "say" }, "The name comes from an older version of the game, so it may differ a little in yours."));
  el.replaceChildren(...real(out));
}

function priceCard(t, r) {
  if (!r || !r.usual) {
    return [h("p", { class: "lead" }, t.shopPrice ? coin(t.shopPrice, false) : "Not for sale"),
      h("p", null, t.shopPrice ? "in a trade goods shop. No need for the auction house." : "Nobody sells it right now.")];
  }
  const v = verdict(house, r);
  const words = {
    high: ["good", `Good time to sell. It's ${v.off}% above its normal price this week.`],
    low: ["warn", `Bad time to sell, good time to buy. It's ${v.off}% below its normal price this week.`],
    normal: ["", "That's about its normal price this week."],
    early: ["", "Too early to say if that's a lot or a little. This page needs two days of prices first."],
    goods: ["warn", ["Don't buy it here. Trade goods shops sell it for ", coin(v.price), "."]],
    shop: ["warn", ["Sell it to any shop instead. A shop pays ", coin(v.pays), ", and that's more than you'd keep here."]],
  }[v.kind];
  return [h("p", { class: "lead" }, coin(r.usual, false)), h("p", null, "usual price for one"),
    h("p", { class: "say " + words[0] }, words[1]),
    h("dl", { class: "facts" },
      fact("Cheapest now", coin(r.low)), fact("For sale", r.qty.toLocaleString("en")), r.others && fact("In other auction houses", coin(r.others)), fact("Sold a day, a guess", r.sold == null ? "Not yet" : amount(r.sold)),
      t.shopPays > 0 && fact("A shop pays", coin(t.shopPays)), t.shopPrice > 0 && fact("Shop price", coin(t.shopPrice))),
    r.versions && h("p", { class: "say" }, "This one comes in several versions with different stats, so the price of yours can differ a lot.")];
}
const fact = (a, b) => h("div", null, h("dt", null, a), h("dd", null, b));

function craftCard(x) {
  const per = Math.round(house.cut * 100);
  const times = [1, 5, 10, 20], n = me.make;
  const line = (m, count, sub) => {
    const t = thing(house, m.id), need = m.many * count, have = house.map.get(m.id);
    const few = m.how === "auction" && have.qty < need;
    const src = m.how === "shop" ? "Trade goods shop" : m.how === "make" ? `Make it yourself with ${m.recipe.p}` : few ? `Auction house, only ${have.qty} for sale` : "Auction house";
    return [h("div", { class: "mat" + (sub ? " sub" : "") }, pic(t, "small"),
      h("div", null, h("button", { type: "button", class: "q" + t.quality, onclick: () => choose(m.id) }, `${tidy(need)} ${t.name}`), h("small", { class: few && "warn" }, src)),
      m.how === "make" ? "" : coin(m.each * need, false)),
    ...(m.how === "make" ? m.mats.flatMap((y) => line(y, need / m.recipe.n, true)) : [])];
  };
  return [h("p", { class: "lead up" }, "+", coin(x.keep, false)), h("p", null, `what you'd keep for one. ${soldText(x.row)}.`),
    x.rare && h("p", { class: "say warn" }, x.odd ? ["Risky: other auction houses ask about ", coin(x.row.others), ", so it may not sell for this much here."] : x.row.sold == null ? "Risky: only a few people sell it, so the price may not hold." : "Risky: it hardly ever sells, so you could wait a long time."),
    h("dl", { class: "sum" }, sum("Sells for about", coin(x.sell, false)), sum(`The auction house keeps ${per}%`, ["-", coin(x.fee, false)]), sum("Materials", ["-", coin(x.cost, false)]), sum("You keep", ["+", coin(x.keep, false)])),
    h("h2", null, "Shopping list", h("span", { class: "count" }, "Make", times.map((k) => chip(String(k), n === k, () => { me.make = k; drawSide(); })))),
    h("div", null, x.mats.flatMap((m) => line(m, n / x.recipe.n))),
    n > 1 && x.row.sold != null && n > x.row.sold * 2 && h("p", { class: "say warn" }, `Only about ${amount(x.row.sold)} sell in a day, so ${n} may take a while.`),
    x.slow && h("p", { class: "say warn" }, "In the older game you had to wait a day or more before you could make another one, so don't plan on many at once."),
    x.recipe.n > 1 && h("p", { class: "say" }, `One craft gives you ${x.recipe.n}.`),
    h("p", { class: "say" }, `You need the recipe and enough ${x.recipe.p} skill. ${FROM[x.recipe.w] || "Look in your profession window to see if you know it."}`)];
}
const sum = (a, b) => h("div", null, h("dt", null, a), h("dd", null, b));
const tidy = (n) => String(Math.ceil(n - 1e-9));

function howToMake(t) {
  const list = book.get(t.id) || [];
  if (!list.length) return [];
  const r = list[0], row = house.map.get(t.id), sell = sellPrice(row);
  const parts = r.m.map(([id, many]) => chip(`${many} ${thing(house, id).name}`, false, () => choose(id)));
  let note = null;
  if (sell && !house.worth.some((x) => x.id === t.id)) note = "Making it to sell doesn't pay right now.";
  return [h("h2", null, `Made with ${r.p}`), h("div", { class: "links" }, parts), note && h("p", { class: "say" }, note)];
}
function usedIn(t) {
  const list = house.worth.filter((x) => !x.rare && x.recipe.m.some(([id]) => id === t.id)).sort(ORDER.best).slice(0, 6);
  if (!list.length) return [];
  return [h("h2", null, "Worth making with it"), h("div", { class: "links" }, list.map((x) => chip([x.name, " ", h("span", { class: "up" }, "+", coin(x.keep))], false, () => { me.tab = "craft"; choose(x.id); })))];
}

// ---------- price over time ----------
async function drawHistory(box, id) {
  const mine = ++turn, name = `p/${key()}/${id % 32}.json`;
  try { shards[name] ||= await read(name); } catch { return; }
  if (mine !== turn) return;
  const data = shards[name][id];
  if (!data) return;
  const hours = data.h.map(([x, y]) => [x * 3600, y]);
  const days = data.d.filter((d) => d[1]).map((d) => [d[0] * 86400, d[1], d[2], d[3]]);
  const span = days.length < 2 ? "h" : me.span, pts = span === "h" ? hours : days;
  if (pts.length < 2) { box.replaceChildren(h("h2", null, "Price over time"), h("p", { class: "say" }, "The line starts once there are two updates to compare.")); return; }
  const set = (k) => { me.span = k; drawHistory(box, id); };
  box.replaceChildren(...real([h("h2", null, "Price over time", days.length >= 2 && h("span", { class: "count" }, chip("3 days", span === "h", () => set("h")), chip("4 weeks", span === "d", () => set("d")))),
    chart(pts, span), days.length >= 2 && h("details", { class: "table" }, h("summary", null, "Day by day"),
      h("table", null, h("tr", null, h("th", null, "Day"), h("th", null, "Usual price"), h("th", null, "For sale")),
        days.slice().reverse().map((d) => h("tr", null, h("td", null, day(d[0])), h("td", null, coin(d[1])), h("td", null, d[2].toLocaleString("en"))))))]));
}
const day = (t) => new Date(t * 1000).toLocaleDateString("en", { month: "short", day: "numeric", timeZone: "UTC" });
const clock = (t) => new Date(t * 1000).toLocaleString("en", { weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

function chart(pts, span) {
  const W = 560, H = 190, L = 58, R = 12, T = 12, B = 26;
  let lo = Math.min(...pts.map((p) => p[1])), hi = Math.max(...pts.map((p) => p[1]));
  const pad = Math.max((hi - lo) * 0.15, hi * 0.04, 1);
  lo = Math.max(0, lo - pad); hi += pad;
  const a = pts[0][0], b = pts[pts.length - 1][0];
  const X = (t) => L + ((t - a) / (b - a)) * (W - L - R), Y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Usual price from ${money(pts[0][1], true).map((x) => x.join("")).join(" ")} to ${money(pts[pts.length - 1][1], true).map((x) => x.join("")).join(" ")}` });
  const defs = s("defs"), fade = s("linearGradient", { id: "fade", x1: 0, x2: 0, y1: 0, y2: 1 });
  fade.append(s("stop", { offset: 0, "stop-color": "#d9a441", "stop-opacity": 0.22 }), s("stop", { offset: 1, "stop-color": "#d9a441", "stop-opacity": 0 }));
  defs.append(fade); svg.append(defs);
  for (const f of [0.12, 0.5, 0.88]) {
    const v = lo + (hi - lo) * f, y = Y(v), text = s("text", { x: L - 8, y: y + 4, "text-anchor": "end" });
    text.textContent = money(v, true).map((x) => x.join("")).slice(0, v >= 1e6 ? 1 : 2).join(" ");
    svg.append(s("line", { class: "grid", x1: L, x2: W - R, y1: y, y2: y }), text);
  }
  // a missing stretch is left open, so the line never pretends to know
  const gap = (span === "h" ? 5 : 2) * (span === "h" ? 3600 : 86400), runs = [[pts[0]]];
  for (let i = 1; i < pts.length; i++) (pts[i][0] - pts[i - 1][0] > gap ? runs[runs.push([]) - 1] : runs[runs.length - 1]).push(pts[i]);
  for (const run of runs) {
    const d = run.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join("");
    if (run.length > 1) svg.append(s("path", { class: "area", d: `${d}L${X(run[run.length - 1][0]).toFixed(1)} ${H - B}L${X(run[0][0]).toFixed(1)} ${H - B}Z` }), s("path", { class: "line", d }));
    else svg.append(s("circle", { class: "dot", cx: X(run[0][0]), cy: Y(run[0][1]), r: 4 }));
  }
  const label = span === "h" ? clock : day;
  for (const [t, anchor] of [[a, "start"], [b, "end"]]) { const x = s("text", { x: X(t), y: H - 6, "text-anchor": anchor }); x.textContent = label(t); svg.append(x); }
  const hair = s("line", { class: "hair", y1: T, y2: H - B, visibility: "hidden" }), dot = s("circle", { class: "dot", r: 5, cx: X(b), cy: Y(pts[pts.length - 1][1]) });
  svg.append(hair, dot);
  const tip = h("div", { class: "tip", hidden: true }), box = h("div", { class: "chart" }, svg, tip);
  const show = (e) => {
    const r = svg.getBoundingClientRect(), scale = Math.min(r.width / W, r.height / H), left = (r.width - W * scale) / 2;
    const x = (e.clientX - r.left - left) / scale, p = pts.reduce((m, q) => (Math.abs(X(q[0]) - x) < Math.abs(X(m[0]) - x) ? q : m));
    for (const [k, v] of [["x1", X(p[0])], ["x2", X(p[0])], ["visibility", "visible"]]) hair.setAttribute(k, v);
    dot.setAttribute("cx", X(p[0])); dot.setAttribute("cy", Y(p[1]));
    tip.hidden = false;
    tip.replaceChildren(h("span", null, label(p[0])), coin(p[1]));
    tip.style.left = Math.min(Math.max(left + X(p[0]) * scale, 80), r.width - 80) + "px";
  };
  svg.addEventListener("pointermove", show);
  svg.addEventListener("pointerdown", show);
  svg.addEventListener("pointerleave", () => { tip.hidden = true; hair.setAttribute("visibility", "hidden"); dot.setAttribute("cx", X(b)); dot.setAttribute("cy", Y(pts[pts.length - 1][1])); });
  return box;
}

// ---------- putting it together ----------
let cameFrom = null;
function choose(id) {
  if (id && !me.item) cameFrom = document.activeElement;
  me.item = id;
  me.make = 1;
  drawTabs();
  me.tab === "craft" ? drawCraft() : markFound();
  drawSide();
  remember();
  $("side").scrollTop = 0;
  if (id && matchMedia("(max-width: 900px)").matches) $("side").focus();
  else if (!id && cameFrom && cameFrom.isConnected) cameFrom.focus();
}
function markFound() {
  const at = $("list").querySelector(".rows"), top = at ? at.scrollTop : 0;
  if (!$("list").querySelector(".find")) { drawFind(); return; }
  drawFind();
  $("list").querySelector(".rows").scrollTop = top;
}
function draw() {
  if (!house) return;
  drawTabs();
  me.tab === "craft" ? drawCraft() : drawFind();
  drawSide();
  drawFresh();
}
function sorry(title, text) {
  house = null;
  document.body.classList.remove("open");
  $("list").replaceChildren(empty(title, text));
  $("side").replaceChildren(empty("No prices to show", "They come back by themselves once the next update works."));
  $("fresh").textContent = "";
}
async function pickHouse(push = true) {
  if (!houseNumber()) { // this mix has no auction house yet, so take the nearest one that has
    const any = Object.values(index.houses);
    const near = any.find((x) => x.region === me.region && x.rules === me.rules) || any.find((x) => x.region === me.region) || any[0];
    Object.assign(me, { region: near.region, rules: near.rules, side: near.side });
  }
  drawWhere();
  const k = key(), mine = (pickHouse.turn = (pickHouse.turn || 0) + 1);
  let data;
  try { data = await read(`h/${k}.json`); } catch { if (mine === pickHouse.turn) sorry("The prices didn't load", "Check your internet connection, then reload the page."); return; }
  if (mine !== pickHouse.turn) return;
  if (now() - data.at > TOO_OLD) { sorry("These prices are too old", "The hourly update has been off for four weeks, so they were taken down."); return; }
  house = openHouse(data.items, items, me.side);
  house.at = data.at;
  house.worth = worthMaking(house, recipes);
  book = recipesByResult(recipes, me.side);
  if (me.item && !items[me.item]) me.item = null;
  shards = {};
  draw();
  if (push) remember();
}
async function start(first) {
  try {
    const fresh = await read("index.json");
    if (!first && index && fresh.made === index.made) return;
    [items, recipes] = await Promise.all([read("items.json"), read("recipes.json")]);
    index = fresh;
  } catch {
    if (first) { sorry("The prices didn't load", "Check your internet connection, then reload the page."); }
    return;
  }
  const typing = document.activeElement && document.activeElement.matches("input.find, select");
  if (first || !typing) await pickHouse(first);
  if (first && !location.hash) remember();
}

$("home").addEventListener("click", (e) => { e.preventDefault(); Object.assign(me, { tab: "craft", item: null, text: "" }); draw(); remember(); });
addEventListener("popstate", () => { const before = key(); if (fromHash()) { key() !== before ? pickHouse(false) : draw(); } });
addEventListener("keydown", (e) => { if (e.key === "Escape" && me.item) choose(null); });
setInterval(drawFresh, 30000);
setInterval(() => { if (!document.hidden) start(false); }, 5 * 60000);
recall();
start(true);

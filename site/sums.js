// The sums behind the page. Nothing in here touches the screen, so all of it can be tested.

export const CUT = { A: 0.05, H: 0.05, B: 0.15 };

export function money(copper, short) {
  if (copper == null) return [];
  let c = Math.round(Math.abs(copper));
  const g = Math.floor(c / 10000), s = Math.floor(c / 100) % 100;
  c %= 100;
  const out = [];
  if (g) out.push([g, "g"]);
  if (s) out.push([s, "s"]);
  if (c || !out.length) out.push([c, "c"]);
  if (short && g >= 10) return out.slice(0, 1);
  return short ? out.slice(0, 2) : out;
}

export function ago(seconds) {
  const m = Math.max(0, Math.floor(seconds / 60));
  if (m < 1) return "just now";
  if (m < 60) return m + (m === 1 ? " minute ago" : " minutes ago");
  const h = Math.floor(m / 60);
  if (h < 48) return h + (h === 1 ? " hour ago" : " hours ago");
  return Math.floor(h / 24) + " days ago";
}

/** One auction house, ready to ask. rows: [id, cheapest, usual, for sale, listings, sold a day, day ago, week, versions, usual elsewhere] */
export function openHouse(rows, items, side) {
  const map = new Map();
  for (const r of rows) {
    const t = items[r[0]];
    if (!t) continue;
    map.set(r[0], {
      id: r[0], low: r[1], usual: r[2], qty: r[3], count: r[4], sold: r[5], day: r[6], week: r[7], versions: !!r[8], others: r[9] || null,
    });
  }
  return { map, items, side, cut: CUT[side] };
}

export const thing = (house, id) => {
  const t = house.items[id] || ["Unknown thing", 1, "", 0, 0, 0];
  return { id: +id, name: t[0], quality: t[1], picture: t[2], shopPays: t[3], shopPrice: t[4], olderName: !!t[5] };
};

// In the older game these had a waiting time of a day or more between two crafts. Blizzard's list doesn't say,
// so they are never counted as "make it yourself" inside something else.
const SLOW = new Set(["Tailoring 14342", "Leatherworking 15409",
  ...[3577, 6037, 7068, 7076, 7078, 7080, 7082, 12360, 12803, 12808].map((id) => "Alchemy " + id)]);
export const isSlow = (recipe) => SLOW.has(`${recipe.p} ${recipe.o}`);

/** The cheapest way to get one of something: buy it, get it in a shop, or make it. */
export function costOf(house, book, id, seen = []) {
  const ways = [];
  const t = thing(house, id), row = house.map.get(id);
  if (t.shopPrice) ways.push({ how: "shop", each: t.shopPrice });
  if (row && row.usual) ways.push({ how: "auction", each: row.usual });
  if (!seen.includes(id) && seen.length < 4) {
    for (const r of book.get(id) || []) {
      if (isSlow(r)) continue;
      const mats = costAll(house, book, r, [...seen, id]);
      if (mats) ways.push({ how: "make", each: mats.total / r.n, recipe: r, mats: mats.list });
    }
  }
  if (!ways.length) return null;
  ways.sort((a, b) => a.each - b.each);
  // making a part yourself needs the profession too, so it has to be clearly cheaper
  const best = ways[0], buy = ways.find((w) => w.how !== "make");
  return best.how === "make" && buy && best.each > buy.each * 0.9 ? buy : best;
}

function costAll(house, book, recipe, seen) {
  let total = 0;
  const list = [];
  for (const [id, many] of recipe.m) {
    const c = costOf(house, book, id, seen);
    if (!c) return null;
    total += c.each * many;
    list.push({ id, many, ...c });
  }
  return { total, list };
}

export function recipesByResult(recipes, side) {
  const book = new Map();
  for (const r of recipes) {
    if (r.f && side !== "B" && r.f !== side) continue;
    if (!book.has(r.o)) book.set(r.o, []);
    book.get(r.o).push(r);
  }
  return book;
}

/** What you'd likely get for it: today's usual price, or the week's if that is lower. */
export function sellPrice(row) {
  if (!row || !row.usual) return null;
  return row.week ? Math.min(row.usual, row.week) : row.usual;
}

/** Everything that brings in more than it costs. rare = hardly ever sells, or a price that can't be trusted. */
export function worthMaking(house, recipes) {
  const book = recipesByResult(recipes, house.side), out = [];
  for (const [id, list] of book) {
    const row = house.map.get(id), sell = sellPrice(row);
    if (!sell) continue;
    let best = null;
    for (const r of list) {
      const mats = costAll(house, book, r, [id]);
      if (!mats) continue;
      const cost = Math.round(mats.total / r.n), fee = Math.round(sell * house.cut), keep = sell - fee - cost;
      if (!best || keep > best.keep) best = { id, recipe: r, sell, fee, cost, keep, mats: mats.list, row };
    }
    if (!best || best.keep < 1 || best.keep < best.cost * 0.05) continue;
    const t = thing(house, id);
    best.name = t.name;
    // asking much more than every other house does is no sign that anybody pays it
    best.odd = !!row.others && sell > row.others * 2.5;
    best.rare = best.odd || (row.sold == null ? row.count < 3 : row.sold < 1);
    best.shopWins = t.shopPays >= sell - best.fee;
    if (best.shopWins) continue;
    best.slow = isSlow(best.recipe);
    best.score = best.keep * Math.min(row.sold == null ? 1 : row.sold, best.slow ? 1 : 5);
    out.push(best);
  }
  return out;
}

export const ORDER = {
  best: (a, b) => b.score - a.score,
  profit: (a, b) => b.keep - a.keep,
  cheap: (a, b) => a.cost - b.cost,
};

/** Is now a good time? Only says so when there is a week to compare with. */
export function verdict(house, row) {
  if (!row || !row.usual) return { kind: "none" };
  const pays = thing(house, row.id).shopPays;
  if (pays && pays >= row.usual * (1 - house.cut)) return { kind: "shop", pays };
  const price = thing(house, row.id).shopPrice;
  if (price && row.usual > price) return { kind: "goods", price };
  if (!row.week) return { kind: "early" };
  const off = Math.round((row.usual / row.week - 1) * 100);
  if (off >= 15) return { kind: "high", off };
  if (off <= -15) return { kind: "low", off: -off };
  return { kind: "normal" };
}

export const change = (row) => (row.day && row.usual ? Math.round((row.usual / row.day - 1) * 100) : null);

/** Search: names that start with the words first, then names that hold every word. */
export function search(house, text, limit = 60) {
  const words = text.toLowerCase().replace(/[^\p{L}\p{N}' ]/gu, " ").split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const all = [];
  for (const row of house.map.values()) {
    const name = house.items[row.id][0].toLowerCase();
    if (!words.every((w) => name.includes(w))) continue;
    const start = name.startsWith(words.join(" ")) ? 0 : name.split(" ").some((n) => n.startsWith(words[0])) ? 1 : 2;
    all.push([start, row.qty ? 0 : 1, name.length, name, row]);
  }
  all.sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2] || (a[3] < b[3] ? -1 : 1));
  return all.slice(0, limit).map((x) => x[4]);
}

export function toplist(house, kind, limit = 40) {
  const rows = [...house.map.values()].filter((r) => r.usual && r.count >= 3);
  if (kind === "sold") {
    const known = rows.filter((r) => r.sold);
    return (known.length ? known.sort((a, b) => b.sold - a.sold) : rows.sort((a, b) => b.qty - a.qty)).slice(0, limit);
  }
  const moved = rows.filter((r) => change(r) != null && r.count >= 5 && r.usual >= 50 && (r.sold == null || r.sold >= 1));
  if (kind === "up") return moved.filter((r) => change(r) >= 5).sort((a, b) => change(b) - change(a)).slice(0, limit);
  return moved.filter((r) => change(r) <= -5).sort((a, b) => change(a) - change(b)).slice(0, limit);
}

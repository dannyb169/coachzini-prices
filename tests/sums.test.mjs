import assert from "node:assert/strict";
import test from "node:test";
import { ORDER, ago, change, costOf, isSlow, money, openHouse, recipesByResult, search, toplist, verdict, worthMaking } from "../site/sums.js";

//            name, quality, picture, shop pays, shop price, older
const items = { 1: ["Linen Cloth", 1, "", 13, 0, 0], 2: ["Bolt of Linen Cloth", 1, "", 40, 0, 0], 3: ["Coarse Thread", 1, "", 2, 10, 0],
  4: ["Linen Bag", 1, "", 100, 0, 0], 5: ["Heavy Linen Bandage", 1, "", 20, 0, 0], 6: ["Vendor Trash", 0, "", 900, 0, 0], 7: ["Odd Belt", 2, "", 1, 0, 0] };
//            id, low, usual, qty, count, sold, day, week, versions
const rows = [[1, 20, 25, 500, 40, 300, 20, 30, 0], [2, 100, 120, 50, 9, 20, 120, 120, 0], [4, 900, 1000, 12, 6, 8, 900, 1200, 0],
  [5, 30, 40, 80, 9, 30, 41, 40, 0], [6, 800, 900, 5, 5, 3, null, null, 0], [7, 5000, 5000, 1, 1, null, null, null, 0]];
const recipes = [{ p: "Tailoring", o: 2, n: 1, m: [[1, 2]] }, { p: "Tailoring", o: 4, n: 1, m: [[2, 3], [3, 3]], w: "trainer" }, { p: "First Aid", o: 5, n: 1, m: [[1, 2]] },
  { p: "X", o: 6, n: 1, m: [[3, 1]] }, { p: "X", o: 7, n: 2, m: [[1, 4]] }, { p: "X", o: 9, n: 1, m: [[8, 1]] }];
const H = openHouse(rows, items, "H"), B = recipesByResult(recipes, "H");

test("money", () => {
  const t = (n, s) => money(n, s).map((x) => x.join("")).join(" ");
  assert.equal(t(0), "0c"); assert.equal(t(99), "99c"); assert.equal(t(100), "1s"); assert.equal(t(12345), "1g 23s 45c");
  assert.equal(t(12345, true), "1g 23s"); assert.equal(t(1234567, true), "123g"); assert.equal(t(10001), "1g 1c"); assert.equal(t(99.6), "1s");
});
test("age", () => { assert.equal(ago(20), "just now"); assert.equal(ago(61), "1 minute ago"); assert.equal(ago(7300), "2 hours ago"); assert.equal(ago(3 * 86400), "3 days ago"); });

test("the cheapest way to get a thing", () => {
  assert.deepEqual([costOf(H, B, 3).how, costOf(H, B, 3).each], ["shop", 10]);
  assert.deepEqual([costOf(H, B, 1).how, costOf(H, B, 1).each], ["auction", 25]);
  assert.deepEqual([costOf(H, B, 2).how, costOf(H, B, 2).each], ["make", 50]);
  assert.equal(costOf(H, B, 8), null);
});
test("things that make each other don't loop", () => {
  const loop = recipesByResult([{ p: "A", o: 1, n: 1, m: [[2, 1]] }, { p: "A", o: 2, n: 1, m: [[1, 1]] }], "H");
  assert.equal(costOf(H, loop, 2).each, 25);
});
test("things with a waiting time are bought, not made on the spot", () => {
  const things = { ...items, 14342: ["Mooncloth", 1, "", 0, 0, 0] }, sale = [...rows, [14342, 900, 900, 9, 9, 2, 900, 900, 0]];
  const made = [{ p: "Tailoring", o: 14342, n: 1, m: [[1, 2]] }], h = openHouse(sale, things, "H");
  assert.equal(costOf(h, recipesByResult(made, "H"), 14342).how, "auction");
  assert.equal(worthMaking(h, made)[0].slow, true);
  assert.equal(isSlow({ p: "Mining", o: 3577 }), false);   // smelting has no waiting time
});
test("what's worth making, worked out by hand", () => {
  const w = worthMaking(H, recipes), bag = w.find((x) => x.id === 4);
  // sells at the lower of today 1000 and the week 1200, fee 50, 3 bolts at 50 and 3 thread at 10
  assert.deepEqual([bag.sell, bag.fee, bag.cost, bag.keep, bag.rare], [1000, 50, 180, 770, false]);
  assert.equal(w.some((x) => x.id === 5), false);      // 40 - 2 - 50 loses money
  assert.equal(w.some((x) => x.id === 6), false);      // a shop pays more
  assert.equal(w.find((x) => x.id === 7).rare, true);  // one seller only
  assert.equal(w.find((x) => x.id === 7).cost, 50);    // 4 cloth give 2
  assert.equal(w.some((x) => x.id === 9), false);
  const neutral = worthMaking(openHouse(rows, items, "B"), recipes).find((x) => x.id === 4);
  assert.equal(neutral.fee, 150);
  assert.equal(w.sort(ORDER.profit)[0].id, 7);
});
test("a price far above every other house is risky", () => {
  const dear = (others) => worthMaking(openHouse(rows.map((r) => (r[0] === 4 ? [...r, others] : r)), items, "H"), recipes).find((x) => x.id === 4);
  assert.equal(dear(300).rare, true); assert.equal(dear(500).rare, false); assert.equal(dear(null).rare, false);
});
test("recipes for the other side are left out", () => {
  const r = [{ p: "A", o: 1, n: 1, m: [[3, 1]], f: "A" }];
  assert.equal(recipesByResult(r, "H").size, 0); assert.equal(recipesByResult(r, "A").size, 1); assert.equal(recipesByResult(r, "B").size, 1);
});
test("good or bad time", () => {
  const v = (id) => verdict(H, H.map.get(id));
  assert.deepEqual(v(1), { kind: "low", off: 17 }); assert.deepEqual(v(5), { kind: "normal" }); assert.equal(v(7).kind, "early"); assert.equal(v(6).kind, "shop");
  assert.deepEqual(verdict(H, { id: 3, usual: 50 }), { kind: "goods", price: 10 });
  assert.equal(verdict(H, undefined).kind, "none"); assert.equal(change(H.map.get(4)), 11); assert.equal(change(H.map.get(7)), null);
});
test("search and lists", () => {
  assert.deepEqual(search(H, "linen").map((r) => r.id), [4, 1, 2, 5]); assert.equal(search(H, "bolt cloth")[0].id, 2);
  assert.equal(search(H, "  ").length, 0); assert.equal(search(H, "zzz").length, 0); assert.equal(search(H, ".*(").length, 0);
  assert.deepEqual(toplist(H, "sold").map((r) => r.id), [1, 5, 2, 4, 6]);
  assert.deepEqual(toplist(H, "up").map((r) => r.id), [4]); // 1 is too cheap to matter
});

"""Prints a few well known items in every auction house, to compare by eye with another source.
python3 tests/spot.py public"""
import json
import sys

OUT = sys.argv[1]
WELL_KNOWN = [2589, 2592, 4306, 4338, 14047, 2770, 2772, 2318, 4304, 765, 2447, 929, 858]


def money(c):
    return "-" if c is None else f"{c // 10000}g {c // 100 % 100}s {c % 100}c"


def load(name):
    with open(f"{OUT}/data/{name}.json", encoding="utf-8") as f:
        return json.load(f)


items, houses = load("items"), load("index")["houses"]
rows = {h: {r[0]: r for r in load(f"h/{h}")["items"]} for h in houses}
print("item | house | cheapest | usual | for sale | auctions | sold a day")
for i in WELL_KNOWN:
    for h, about in houses.items():
        r = rows[h].get(i)
        if r and about["side"] != "B":
            print(f"{items.get(str(i), ['?'])[0]} | {h} {about['rules']} {about['side']} | {money(r[1])} | {money(r[2])} "
                  f"| {r[3]} | {r[4]} | {r[5]}")
for h in houses:
    named = sum(str(i) in items for i in rows[h])
    assert named, h
    print(f"{h}: {len(rows[h])} items, {named} with a name")
# Two that are easy to mix up
for r in load("recipes"):
    if r["o"] in (7920, 7921):
        print(items[str(r["o"])][0], r["o"], "=", ", ".join(f"{n} {items[str(i)][0]}" for i, n in r["m"]), "|", r.get("w", "no word on where to learn it"))

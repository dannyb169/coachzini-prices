"""Names, pictures, shop prices and recipes, from Blizzard's own lists.
Each one is read again before it is 26 days old and dropped at 29: Blizzard's limit is 30 days."""
import time
from concurrent.futures import ThreadPoolExecutor

from feed import FeedError

DAY = 86400
FRESH, GONE, RETRY = 25 * DAY, 29 * DAY, 5 * DAY
STATIC = "static-forever"
OLDER = ("static-classic1x", "static-classic")     # same item numbers in the older game
PICTURES = "https://render.worldofwarcraft.com/"
QUALITY = {"POOR": 0, "COMMON": 1, "UNCOMMON": 2, "RARE": 3, "EPIC": 4, "LEGENDARY": 5}


def _name(thing):
    n = (thing or {}).get("name")
    if isinstance(n, dict):
        n = n.get("en_US")
    return n.strip() if isinstance(n, str) and n.strip() else None


def read_item(feed, region, item, now):
    """-> {"t", "n" name, "q" quality, "i" picture, "s" shop pays, "b" shop price each, "old": True if from the older game}"""
    for space in (STATIC,) + OLDER:
        try:
            data, _ = feed.get(region, f"/data/wow/item/{item}", space)
        except FeedError:
            if space == STATIC:
                raise
            continue
        if not data or not _name(data):
            continue
        out = {"t": now, "n": _name(data), "q": QUALITY.get((data.get("quality") or {}).get("type"), 1),
               "s": data.get("sell_price") or 0}
        price, count = data.get("purchase_price") or 0, data.get("purchase_quantity") or 1
        if price:
            out["b"] = max(1, round(price / max(1, count)))
        if space != STATIC:
            out["old"] = True
        try:
            media, _ = feed.get(region, f"/data/wow/media/item/{item}", space)
            for a in (media or {}).get("assets") or ():
                if a.get("key") == "icon" and str(a.get("value", "")).startswith(PICTURES):
                    out["i"] = a["value"]
        except FeedError:
            pass                 # the page draws a letter instead
        return out
    return {"t": now, "n": None}


def refresh_items(feed, region, items, wanted, now, limit=2500, workers=24, seconds=480, say=print):
    """Reads what is missing or old, most wanted first, for at most `seconds`; the next run goes on.
    `items` is changed in place."""
    for k in [k for k, v in items.items() if now - v["t"] > GONE]:
        del items[k]
    todo = []
    for i in wanted:
        have = items.get(str(i))
        if have is None or now - have["t"] > (FRESH if have.get("n") else RETRY):
            todo.append(i)
    left, todo = max(0, len(todo) - limit), todo[:limit]
    end = time.monotonic() + seconds

    def one(i):
        if time.monotonic() > end:
            return i, None
        try:
            return i, read_item(feed, region, i, now)
        except FeedError as e:
            return i, str(e)
    failed = late = 0
    with ThreadPoolExecutor(workers) as pool:
        for i, got in pool.map(one, todo):
            if got is None:
                late += 1
            elif isinstance(got, str):
                failed += 1
            else:
                items[str(i)] = got
    if todo:
        say(f"Items: read {len(todo) - failed - late}, failed {failed}, still to read {left + late}")
    return left + late + failed


def read_recipes(feed, region, now, workers=24, say=print):
    """Walks Blizzard's profession lists. -> {"t", "list": [...], "names": {item: name}} or None"""
    index, _ = feed.get(region, "/data/wow/profession/index", STATIC)
    todo = []
    for p in (index or {}).get("professions") or ():
        prof, _ = feed.get(region, f"/data/wow/profession/{p['id']}", STATIC)
        for tier in (prof or {}).get("skill_tiers") or ():
            data, _ = feed.get(region, f"/data/wow/profession/{p['id']}/skill-tier/{tier['id']}", STATIC)
            for cat in (data or {}).get("categories") or ():
                todo += [(_name(prof) or _name(p), r["id"]) for r in cat.get("recipes") or () if r.get("id")]
    todo = list(dict.fromkeys(todo))
    names, out, failed = {}, [], 0

    def one(job):
        try:
            return job[0], feed.get(region, f"/data/wow/recipe/{job[1]}", STATIC)[0]
        except FeedError:
            return job[0], False
    with ThreadPoolExecutor(workers) as pool:
        for prof, r in pool.map(one, todo):
            if r is False:
                failed += 1
            if not r:
                continue
            for x in r.get("reagents") or ():
                if _name(x.get("reagent")):
                    names[str(x["reagent"]["id"])] = _name(x["reagent"])
            out += shape_recipe(prof, r, names)
    say(f"Recipes: {len(todo)} listed, {len(out)} usable, {failed} failed")
    if failed > len(todo) / 10:
        return None                # a bad moment; keep the older list and try again next time
    return {"t": now, "list": out, "names": names} if out else None


def shape_recipe(prof, r, names):
    mats = [[x["reagent"]["id"], x.get("quantity") or 1] for x in r.get("reagents") or ()
            if (x.get("reagent") or {}).get("id")]
    if not mats or len(mats) != len(r.get("reagents")):
        return []
    c = r.get("crafted_quantity") or {}
    count = c.get("value") or c.get("minimum") or 1
    out = []
    for key, side in (("crafted_item", None), ("alliance_crafted_item", "A"), ("horde_crafted_item", "H")):
        made = r.get(key) or {}
        if made.get("id"):
            if _name(made):
                names[str(made["id"])] = _name(made)
            row = {"p": prof, "o": made["id"], "n": count, "m": mats}
            if side:
                row["f"] = side
            if row not in out:
                out.append(row)
    return out


def merge_recipes(blizzard, builtin):
    """Blizzard's list wins; ours only fills holes and says where a recipe is learned."""
    where = {(r["p"], r["o"]): r["w"] for r in builtin}
    out, have = [], set()
    for r in blizzard:
        have.add((r["p"], r["o"]))
        w = where.get((r["p"], r["o"]))
        out.append({**r, "w": w} if w else r)
    return out + [r for r in builtin if (r["p"], r["o"]) not in have]


def differences(blizzard, builtin):
    """Recipes where the two lists don't agree, for the check report."""
    theirs = {}
    for r in blizzard:
        theirs.setdefault((r["p"], r["o"]), []).append(sorted(r["m"]))
    return [(r["p"], r["o"], sorted(r["m"]), theirs[(r["p"], r["o"])]) for r in builtin
            if (r["p"], r["o"]) in theirs and sorted(r["m"]) not in theirs[(r["p"], r["o"])]]

"""One run: read the auction houses that have something new, update the history, write the page's data.

  python collector/build.py --state state --out public            the hourly run
  python collector/build.py --state state --out public --report   the same, and prints a check report
"""
import argparse
import gzip
import json
import os
import shutil
import sys
import time
import urllib.request

import facts
import prices
from feed import BadKey, Feed, FeedError

HERE = os.path.dirname(os.path.abspath(__file__))
REGIONS = ("eu", "us")
# Every ruleset lists the same houses, so they are told apart by number. Several people who read
# this feed agree on these numbers; Blizzard has not written them down.
HOUSES = {110: ("pvp", "A"), 113: ("pvp", "H"), 116: ("pvp", "B"),
          111: ("normal", "A"), 114: ("normal", "H"), 117: ("normal", "B"),
          119: ("rp", "A"), 120: ("rp", "H"), 121: ("rp", "B"),
          123: ("rppvp", "A"), 124: ("rppvp", "H"), 125: ("rppvp", "B"),
          112: ("hardcore", "A"), 115: ("hardcore", "H"), 118: ("hardcore", "B")}
SIDE_WORD = {"A": "alliance", "H": "horde", "B": "blackwater"}
SHARDS = 32
SPACE = "dynamic-forever"


def load(path, empty):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return empty


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with gzip.open(path + ".new", "wt", encoding="utf-8", compresslevel=6) as f:
        json.dump(data, f, separators=(",", ":"))
    os.replace(path + ".new", path)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"), ensure_ascii=False)


def check_names(feed, region, say):
    """The houses' own names must still fit our numbers. If not, stop: wrong prices are worse than none."""
    listed, _ = feed.get(region, "/data/wow/ruleset/1/auctions/", SPACE)
    if not listed:
        raise FeedError("The list of auction houses is gone.")
    found = set()
    for h in listed.get("auctions") or ():
        name = str(h.get("name") or "").lower()
        if h.get("id") not in HOUSES:
            say(f"{region}: a new auction house appeared: {h.get('id')} {name}")
            continue
        if name and SIDE_WORD[HOUSES[h["id"]][1]] not in name:
            raise FeedError(f"{region}: house {h['id']} is now called {name}. The numbers changed.")
        found.add(h["id"])
    return found


def read_house(feed, region, number, book, now, say):
    """Adds the newest snapshot to `book`. -> True when there was something new."""
    path = f"/data/wow/ruleset/1/auctions/{number}"
    main, at = feed.get(region, path, SPACE, since=book.get("at"))
    if main is False:
        return False
    goods, goods_at = feed.get(region, path + "/commodities", SPACE)
    auctions = (main or {}).get("auctions") or []
    goods = (goods or {}).get("auctions") or []
    if not auctions and not goods:
        return False
    at = at or goods_at or now
    if at > now + 600 or (book.get("at") and at <= book["at"]):
        return False
    per_item, live, kinds = prices.read_listings(auctions, goods)
    if book.get("live") and len(live) < len(book["live"]) / 5:
        say(f"{region} {number}: only {len(live)} auctions after {len(book['live'])}, skipped as a bad snapshot")
        return False
    seconds = at - book["at"] if book.get("at") else 0
    gone = prices.gone_since(book.get("live"), live, seconds)
    summary = prices.summarise(per_item)
    prices.add_history(book, summary, gone, seconds / 3600, at)
    book.update(at=at, live=live, now={str(i): v for i, v in summary.items()}, kinds=sorted(kinds))
    say(f"{region} {number}: {len(live)} auctions, {len(summary)} different items, "
        f"snapshot {time.strftime('%H:%M', time.gmtime(at))} UTC")
    return True


def write_house(out, region, number, book, others):
    at, rows = book["at"], []
    shards = [{} for _ in range(SHARDS)]
    kinds = set(book["kinds"])
    for item, row in book["items"].items():
        shards[int(item) % SHARDS][item] = {
            "h": row["h"], "d": [[d[0], round(d[1] / d[2]) if d[2] else None, d[3], d[4]] for d in row["d"]]}
        low, usual, qty, count = book["now"].get(item, (None, None, 0, 0))
        rows.append([int(item), low, usual, qty, count, prices.sold_a_day(row, book["watched"], at),
                     prices.day_ago(row, at), prices.week_price(row, at), int(int(item) in kinds),
                     others.get(item)])
    write(f"{out}/data/h/{region}-{number}.json", {"at": at, "items": rows})
    for n, shard in enumerate(shards):
        write(f"{out}/data/p/{region}-{number}/{n}.json", shard)


def run(feed, state, out, site, now=None, regions=REGIONS, say=print):
    now = int(now or time.time())
    builtin = json.load(open(os.path.join(HERE, "builtin.json"), encoding="utf-8"))
    known = load(f"{state}/facts.json.gz", {"items": {}, "recipes": None})
    changed, books, trouble = False, {}, []
    for region in regions:
        try:
            open_houses = check_names(feed, region, say)
        except BadKey:
            raise
        except FeedError as e:
            trouble.append(str(e))
            open_houses = set()
        for number in HOUSES:
            path = f"{state}/{region}-{number}.json.gz"
            book = load(path, {"items": {}, "watched": {}})
            if number in open_houses:
                try:
                    if read_house(feed, region, number, book, now, say):
                        changed = True
                except BadKey:
                    raise
                except FeedError as e:
                    trouble.append(f"{region} {e}")
            if book.get("at"):
                prices.trim(book, now)
                if now - book["at"] > prices.KEEP_DAYS * prices.DAY:
                    if os.path.exists(path):
                        os.remove(path)
                    changed = True
                    continue
                save(path, book)
                books[region, number] = {k: v for k, v in book.items() if k != "live"}
    for t in trouble:
        say("Problem: " + t)
    if not books:
        raise FeedError("No auction house could be read, so nothing was written.")

    say(f"Auction houses done: {feed.tally()}")
    recipes = known["recipes"]
    if recipes and now - recipes["t"] > facts.GONE:
        recipes = None
    if not recipes or now - recipes["t"] > facts.FRESH:
        try:
            recipes = facts.read_recipes(feed, regions[0], now, say=say) or recipes
            changed = True
        except FeedError as e:
            say(f"Problem: recipes: {e}")
    known["recipes"] = recipes
    merged = facts.merge_recipes(recipes["list"] if recipes else [], builtin["recipes"])

    amount = {}
    for r in merged:                                  # recipe things first: the craft list needs them
        for i in [r["o"]] + [m[0] for m in r["m"]]:
            amount[i] = 10 ** 9
    for i in builtin["shop"]:
        amount[i] = 10 ** 9
    for book in books.values():
        for i, v in book["now"].items():
            amount[int(i)] = amount.get(int(i), 0) + v[3]
        for i in book["items"]:
            amount.setdefault(int(i), 0)
    before = len(known["items"])
    left = facts.refresh_items(feed, regions[0], known["items"],
                               sorted(amount, key=lambda i: (-amount[i], i)), now, say=say)
    changed = changed or left or len(known["items"]) != before
    save(f"{state}/facts.json.gz", known)

    if os.path.exists(out):
        shutil.rmtree(out)
    shutil.copytree(site, out)
    today = recipes["names"] if recipes else {}
    shop, things, nameless = set(builtin["shop"]), {}, 0
    for i in sorted(amount):
        k = known["items"].get(str(i)) or {}
        old = bool(k.get("old"))
        name = (None if old else k.get("n")) or today.get(str(i)) or k.get("n") or builtin["names"].get(str(i))
        if not name:
            nameless += 1
            continue
        things[i] = [name, k.get("q", 1), k.get("i", "")[len(facts.PICTURES):], k.get("s", 0),
                     k.get("b", 0) if i in shop else 0, int(old and str(i) not in today)]
    write(f"{out}/data/items.json", things)
    write(f"{out}/data/recipes.json", [r for r in merged if r["o"] in things and all(m[0] in things for m in r["m"])])
    others = prices.elsewhere({house: book["now"] for house, book in books.items()})
    for (region, number), book in books.items():
        write_house(out, region, number, book, others[region, number])
    index = {"made": now, "pictures": facts.PICTURES, "nameless": nameless, "houses": {
        f"{region}-{number}": {"region": region, "rules": HOUSES[number][0], "side": HOUSES[number][1], "at": b["at"]}
        for (region, number), b in books.items()}}
    write(f"{out}/data/index.json", index)
    say(f"Wrote {len(books)} auction houses, {len(things)} named items, {nameless} without a name, "
        f"{len(merged)} recipes. {feed.calls} calls: {feed.tally()}")
    return bool(changed), {"recipes": recipes, "builtin": builtin, "books": books, "trouble": trouble, "things": things}


def report(feed, info, say=print):
    """Answers the questions that could only be settled with a real key."""
    say("\n=== CHECK REPORT ===")
    say(f"Problems: {info['trouble'] or 'none'}")
    main, at = feed.get(REGIONS[0], "/data/wow/ruleset/1/auctions/113", SPACE)
    say(f"Snapshot time in the answer: {at}")
    single, several = {}, {}
    for a in (main or {}).get("auctions") or ():
        if a.get("buyout"):
            (single if (a.get("quantity") or 1) == 1 else several).setdefault(a["item"]["id"], []).append(
                (a["buyout"], a.get("quantity") or 1))
    both = [i for i in several if i in single]
    say(f"Items sold in stacks outside the by-the-piece list: {len(several)}, of which also sold singly: {len(both)}")
    for i in both[:12]:
        say(f"  {i}: one costs {sorted(p for p, _ in single[i])[0]}, stacks {sorted(several[i])[:3]}")
    r = info["recipes"]
    say(f"Blizzard's recipes: {len(r['list']) if r else 0}")
    diff = facts.differences(r["list"], info["builtin"]["recipes"]) if r else []
    say(f"Recipes that differ from our checked list: {len(diff)}")
    for d in diff:
        say(f"  {d}")
    have = {(x["p"], x["o"]) for x in r["list"]} if r else set()
    say(f"On our checked list but not on Blizzard's: {[(x['p'], x['o']) for x in info['builtin']['recipes'] if (x['p'], x['o']) not in have]}")
    gap = [i for i in info["builtin"]["shop"] if not (info["things"].get(i) or [0] * 6)[4]]
    say(f"Shop goods without a shop price: {gap}")


def newest(state):
    """When the newest prices we hold were taken, or 0."""
    if not os.path.isdir(state):
        return 0
    return max((load(f"{state}/{f}", {}).get("at", 0) for f in os.listdir(state) if f != "facts.json.gz" and f.endswith(".gz")),
               default=0)


def newest_live(url):
    """The same for the page as people see it now."""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/data/index.json", timeout=30) as r:
            return max((h["at"] for h in json.load(r)["houses"].values()), default=0)
    except (OSError, ValueError, KeyError):
        return 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--state", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--site", default=os.path.join(HERE, "..", "site"))
    p.add_argument("--report", action="store_true")
    p.add_argument("--live", default="", help="the page's address, to notice when the saved history got lost")
    p.add_argument("--fresh", action="store_true", help="start the history again even so")
    a = p.parse_args()
    sys.stdout.reconfigure(line_buffering=True)       # so a slow run shows where it is
    key, secret = os.environ.get("BLIZZARD_ID", "").strip(), os.environ.get("BLIZZARD_SECRET", "").strip()
    if not key or not secret:
        sys.exit("The Blizzard key is missing. Add BLIZZARD_ID and BLIZZARD_SECRET under Settings, "
                 "Secrets and variables, Actions.")
    feed, start = Feed(key, secret), time.monotonic()

    def say(line):
        print(f"[{int(time.monotonic() - start)} s] {line}" if line and not line.startswith(" ") else line)
    had = newest(a.state)
    if not had and a.live and not a.fresh and time.time() - newest_live(a.live) < 6 * 3600:
        print("::warning::The saved history didn't load, so this run changes nothing. If it stays away, "
              "a new history starts by itself after 6 hours.")
        return done(False)
    try:
        changed, info = run(feed, a.state, a.out, a.site, say=say)
        if a.report:
            report(feed, info)
    except BadKey as e:
        sys.exit(f"Stopped: {e}")
    except FeedError as e:
        if time.time() - had > 86400:
            sys.exit(f"Stopped: {e}")
        print(f"::warning::{e} The page keeps the prices it has, and the next run tries again.")
        return done(False)
    done(changed)


def done(changed):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"changed={'yes' if changed else 'no'}\n")


if __name__ == "__main__":
    main()

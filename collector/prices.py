"""Turns raw auctions into prices. No network in here, so every rule can be tested."""
import math

HOUR = 3600
DAY = 86400
KEEP_HOURS = 72          # hourly points kept
KEEP_DAYS = 28           # daily points kept; Blizzard's limit for its data is 30 days
SURE_LEFT = {"LONG": 2 * HOUR, "VERY_LONG": 12 * HOUR}   # at least this much time was left


def read_listings(auctions, commodities):
    """-> {item: [[price each, how many], ...]}, {auction id: [item, how many, seconds surely left]}, {items with versions}"""
    per_item, live, kinds = {}, {}, {}
    for a in commodities or ():
        item, qty, price = _int(a.get("item", {}).get("id")), _int(a.get("quantity")), _int(a.get("unit_price"))
        if item and qty and price:
            per_item.setdefault(item, []).append([price, qty])
            _watch(live, a, item, qty)
    for a in auctions or ():
        thing = a.get("item", {})
        item, qty, price = _int(thing.get("id")), _int(a.get("quantity")) or 1, _int(a.get("buyout"))
        if not item or not price:
            continue            # bid only: nobody can buy it right now
        # It isn't documented whether a buyout for several is for one or for all of them.
        # Taken as the price for one, so a thing is never shown cheaper than it is.
        per_item.setdefault(item, []).append([price, qty])
        kind = (tuple(sorted(thing.get("bonus_lists") or ())),
                tuple(sorted((m.get("type"), m.get("value")) for m in thing.get("modifiers") or ())))
        kinds.setdefault(item, set()).add(kind)
        _watch(live, a, item, qty)
    return per_item, live, {i for i, k in kinds.items() if len(k) > 1}


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def _watch(live, a, item, qty):
    left = SURE_LEFT.get(a.get("time_left"))
    live[str(a.get("id"))] = [item, qty, left or 0]


def usual_price(listings):
    """The middle price among the cheapest fifth of what is for sale.
    One silly price, high or low, can't move it much."""
    rows = sorted(listings)
    want = max(1, math.ceil(sum(q for _, q in rows) / 5))
    half, seen = (want + 1) / 2, 0
    for price, qty in rows:
        seen += qty
        if seen >= half:
            return price
    return rows[-1][0]


def summarise(per_item):
    """-> {item: [cheapest, usual, how many for sale, how many listings]}"""
    return {i: [min(p for p, _ in rows), usual_price(rows), sum(q for _, q in rows), len(rows)]
            for i, rows in per_item.items()}


def elsewhere(books):
    """For each house, what a thing usually costs in the others: the middle of their usual prices.
    Only for things that at least 3 other houses sell. books: {house: {item: [cheapest, usual, ...]}}"""
    every = {}
    for house, summary in books.items():
        for item, v in summary.items():
            every.setdefault(item, []).append((v[1], house))
    out = {house: {} for house in books}
    for item, rows in every.items():
        rows.sort()
        for _, house in rows:
            others = [p for p, h in rows if h != house]
            if len(others) >= 3:
                out[house][item] = others[(len(others) - 1) // 2]
    return out


def gone_since(before, now, seconds):
    """How many of each item went away between two snapshots although their time wasn't up.
    Sold, or taken back by the seller: Blizzard doesn't say which, so this is a guess.
    None when too much time passed to tell."""
    if not before or seconds <= 0 or seconds > SURE_LEFT["VERY_LONG"]:
        return None
    gone = {}
    for key, (item, qty, left) in before.items():
        if left < seconds:
            continue
        still = now.get(key)
        missing = qty - (still[1] if still and still[0] == item else 0)
        if missing > 0:
            gone[item] = gone.get(item, 0) + missing
    return gone


def add_history(book, summary, gone, hours, at):
    """book: {"items": {item: {"h": [[hour, usual]], "d": [[day, usual sum, points, for sale, gone]]}},
              "watched": {day: hours in which sales could be seen}}"""
    hour, day, items = at // HOUR, at // DAY, book["items"]

    def today(item):
        row = items.setdefault(str(item), {"h": [], "d": []})
        if not row["d"] or row["d"][-1][0] != day:
            row["d"].append([day, 0, 0, 0, 0])
        return row, row["d"][-1]

    for item, (_, usual, qty, _n) in summary.items():
        row, d = today(item)
        if row["h"] and row["h"][-1][0] == hour:
            row["h"][-1][1] = usual
        else:
            row["h"].append([hour, usual])
        d[1] += usual
        d[2] += 1
        d[3] = qty
    if gone is not None:
        for item, count in gone.items():
            today(item)[1][4] += count
        book["watched"][str(day)] = round(book["watched"].get(str(day), 0) + hours, 2)
    trim(book, at)


def trim(book, at):
    hour, day, items = at // HOUR, at // DAY, book["items"]
    book["watched"] = {d: h for d, h in book["watched"].items() if int(d) > day - KEEP_DAYS}
    for item in list(items):
        row = items[item]
        row["h"] = [x for x in row["h"] if x[0] > hour - KEEP_HOURS]
        row["d"] = [x for x in row["d"] if x[0] > day - KEEP_DAYS]
        if not row["h"] and not row["d"]:
            del items[item]


def week_price(row, at):
    """The average of the last 7 full or part days, today left out. None without at least 2 days."""
    day = at // DAY
    days = [d[1] / d[2] for d in row["d"] if day - 7 <= d[0] < day and d[2]]
    return round(sum(days) / len(days)) if len(days) >= 2 else None


def day_ago(row, at):
    """The usual price about a day earlier (22 to 27 hours), or None."""
    hour = at // HOUR
    near = [x for x in row["h"] if 22 <= hour - x[0] <= 27]
    return min(near, key=lambda x: abs(hour - x[0] - 24))[1] if near else None


def sold_a_day(row, watched, at):
    """A guess from the last 3 days. None until 12 hours were watched."""
    day = at // DAY
    hours = sum(h for d, h in watched.items() if int(d) > day - 3)
    if hours < 12:
        return None
    return round(sum(d[4] for d in row["d"] if d[0] > day - 3) / hours * 24, 1)

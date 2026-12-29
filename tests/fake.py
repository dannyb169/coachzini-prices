"""A stand-in for Blizzard's service, in the shape several public clients describe. All prices are made up."""
import gzip
import json
import random
import threading
import time
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

NAMES = {110: "Alliance", 111: "Alliance", 112: "Alliance", 113: "Horde", 114: "Horde", 115: "Horde",
         116: "Blackwater", 117: "Blackwater", 118: "Blackwater", 119: "Alliance", 120: "Horde",
         121: "Blackwater", 123: "Alliance", 124: "Horde", 125: "Blackwater"}


class World:
    """Auctions that change from hour to hour."""

    def __init__(self, builtin, seed=7, extra=0):
        self.builtin, self.rnd = builtin, random.Random(seed)
        self.at = int(time.time()) // 3600 * 3600 - 900
        self.next = 1000
        self.log, self.trouble, self.houses = [], {}, dict(NAMES)
        self.secret_ok = True
        self.base, mats = {}, {}
        for r in builtin["recipes"]:
            mats[r["o"]] = r
        shop = {159: 25, 2320: 10, 2321: 100, 2880: 100, 3371: 4, 3372: 40, 4291: 500, 8343: 2000, 14341: 5000,
                8925: 500, 2604: 50, 2605: 100, 4289: 50, 2692: 40, 6260: 50, 4340: 350, 2325: 1000}
        for i in builtin["shop"]:
            shop.setdefault(i, 100)
        self.shop = shop

        def price(i, depth=0):
            if i in self.base:
                return self.base[i]
            if i in shop:
                return shop[i]
            if i in mats and depth < 6:
                r = mats[i]
                p = sum(price(m, depth + 1) * n for m, n in r["m"]) * self.rnd.uniform(.72, 1.7)
            else:
                p = min(9000, 12 * (1 + i / 900) ** 2) * self.rnd.uniform(.5, 2)
            self.base[i] = max(3, round(p))
            return self.base[i]
        for i in sorted(int(k) for k in builtin["names"]):
            price(i)
        for i in range(extra):
            self.base[900000 + i] = self.rnd.randint(50, 90000)
        self.gear = {i for i in self.base if i in mats and mats[i]["p"] in ("Blacksmithing", "Leatherworking", "Tailoring")
                     and self.rnd.random() < .8}
        self.busy = {i: self.rnd.choice([1, 2, 4, 9, 20]) for i in self.base}
        self.stock = {}
        self.wave = {i: (self.rnd.uniform(0, 6.3), self.rnd.uniform(.03, .16), self.rnd.uniform(-.006, .006)) for i in self.base}
        self.hour = 0

    def _house(self, region, h):
        key = (region, h)
        if key not in self.stock:
            self.stock[key] = {"tilt": self.rnd.uniform(.8, 1.3), "rows": []}
            for _ in range(5):
                self._fill(key)
        return self.stock[key]

    def _fill(self, key):
        import math
        s = self.stock[key]
        for i, b in self.base.items():
            if i in self.shop:
                continue
            phase, size, drift = self.wave[i]
            level = b * s["tilt"] * (1 + size * math.sin(self.hour / 9 + phase) + 25 * drift * math.sin(self.hour / 160))
            for _ in range(self.busy[i] if self.rnd.random() < .5 else 0):
                self.next += 1
                s["rows"].append([self.next, i, 1 if i in self.gear else self.rnd.choice([1, 5, 10, 20]),
                                  max(1, round(level * self.rnd.uniform(.97, 1.35))), self.rnd.randint(9, 24)])

    def tick(self, hours=1):
        for _ in range(hours):
            self.hour += 1
            self.at += 3600
            for key, s in self.stock.items():
                s["rows"].sort(key=lambda r: r[3])
                kept, sold = [], {}
                for r in s["rows"]:
                    r[4] -= 1
                    if r[4] <= 0:
                        continue
                    sold.setdefault(r[1], 0)
                    if sold[r[1]] < self.busy[r[1]] / 3 and self.rnd.random() < .5:
                        sold[r[1]] += 1
                        continue
                    kept.append(r)
                s["rows"] = kept
                self._fill(key)

    def left(self, h):
        return "SHORT" if h < 1 else "MEDIUM" if h < 2 else "LONG" if h < 12 else "VERY_LONG"

    def answer(self, region, path):
        parts = path.strip("/").split("/")
        if path.startswith("/data/wow/ruleset/"):
            if path.endswith("/auctions"):
                return None                       # the slash at the end is needed
            if path.endswith("/auctions/"):
                return {"auctions": [{"id": i, "name": n + " Auction House"} for i, n in self.houses.items()]}
            h = int(parts[5])
            if h in (112, 115, 118):
                return {"id": h, "commodities": {}} if len(parts) == 6 else {}
            rows = self._house(region, h)["rows"]
            if parts[-1] == "commodities":
                return {"auctions": [{"id": a, "item": {"id": i}, "quantity": q, "unit_price": p, "time_left": self.left(t)}
                                     for a, i, q, p, t in rows if i not in self.gear]}
            return {"id": h, "auctions": [{"id": a, "item": {"id": i, "context": 1}, "buyout": p, "bid": p, "quantity": q,
                                           "time_left": self.left(t)} for a, i, q, p, t in rows if i in self.gear]
                    + [{"id": 1, "item": {"id": 2589}, "bid": 5, "quantity": 1, "time_left": "LONG"}]}
        return None

    def static(self, space, path):
        parts = path.strip("/").split("/")
        profs = sorted({r["p"] for r in self.builtin["recipes"]})
        if path == "/data/wow/profession/index":
            return {"professions": [{"id": n + 1, "name": p} for n, p in enumerate(profs)]}
        if path.startswith("/data/wow/profession/") and len(parts) == 4:
            return {"id": int(parts[3]), "name": profs[int(parts[3]) - 1], "skill_tiers": [{"id": 9, "name": "Tier"}]}
        if path.startswith("/data/wow/profession/"):
            p = profs[int(parts[3]) - 1]
            return {"categories": [{"name": "All", "recipes": [{"id": 5000 + n} for n, r in enumerate(self.builtin["recipes"])
                                                               if r["p"] == p]}]}
        if path.startswith("/data/wow/recipe/"):
            r = self.builtin["recipes"][int(parts[3]) - 5000]
            return {"id": 1, "crafted_item": {"id": r["o"], "name": self.name(r["o"])}, "crafted_quantity": {"value": 1},
                    "reagents": [{"reagent": {"id": m, "name": self.name(m)}, "quantity": n} for m, n in r["m"]]}
        i = int(parts[-1])
        missing = i % 5 == 0                      # many lookups fail in the new game's own list
        if space.startswith("static-forever") and missing:
            return None
        if space.startswith("static-classic1x") is False and space.startswith("static-forever") is False:
            return None
        if i >= 900000 and i % 7 == 0:
            return None                           # and some fail everywhere
        if "/media/" in path:
            return {"assets": [{"key": "icon", "value": f"https://render.worldofwarcraft.com/eu/icons/56/i{i}.jpg"}]}
        return {"id": i, "name": self.name(i), "quality": {"type": "UNCOMMON" if i in self.gear else "COMMON"},
                "sell_price": max(1, self.base.get(i, self.shop.get(i, 8)) // 6),
                "purchase_price": self.shop.get(i, 40) * (5 if i == 3371 else 1), "purchase_quantity": 5 if i == 3371 else 1}

    def name(self, i):
        return self.builtin["names"].get(str(i), f"Test Thing {i}")


def serve(world):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body=b"", **head):
            self.send_response(code)
            for k, v in head.items():
                self.send_header(k.replace("_", "-"), v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            if not world.secret_ok:
                return self._send(401)
            self._send(200, b'{"access_token":"tok","expires_in":86399}')

        def do_GET(self):
            u = urlparse(self.path)
            region, path = u.path.split("/", 2)[1], "/" + u.path.split("/", 2)[2]
            space = parse_qs(u.query)["namespace"][0]
            world.log.append((region, path, space))
            if self.headers["Authorization"] != "Bearer tok":
                return self._send(401)
            t = world.trouble.get((region, path)) or world.trouble.get(path)
            if t:
                code = t.pop(0)
                if code == "cut":
                    self.send_response(200)
                    self.send_header("Content-Length", "500")
                    self.end_headers()
                    self.wfile.write(b'{"auct')
                    self.close_connection = True
                    return
                if code:
                    return self._send(code, Retry_After="0")
            live = space.startswith("dynamic-forever")
            data = world.answer(region, path) if live else world.static(space, path)
            if data is None:
                return self._send(404)
            body = gzip.compress(json.dumps(data).encode(), 1)
            head = {"Content_Encoding": "gzip"}
            if live and not path.endswith("/auctions/"):
                head["Last_Modified"] = formatdate(world.at, usegmt=True)
            self._send(200, body, **head)
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_port}"

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "collector"), HERE]
import build, facts, prices  # noqa: E402
from fake import World, serve  # noqa: E402
from feed import Feed, FeedError  # noqa: E402

BUILTIN = json.load(open(os.path.join(HERE, "..", "collector", "builtin.json"), encoding="utf-8"))
SITE = os.path.join(HERE, "..", "site")
H = 3600


class Rules(unittest.TestCase):
    def test_the_usual_price_in_other_houses(self):
        books = {h: {"1": [1, p, 1, 1]} for h, p in (("a", 100), ("b", 110), ("c", 5000), ("d", 120))}
        books["a"]["2"] = [1, 7, 1, 1]
        got = prices.elsewhere(books)
        self.assertEqual({h: v.get("1") for h, v in got.items()}, {"a": 120, "b": 120, "c": 110, "d": 110})
        self.assertNotIn("2", got["a"])      # nobody else sells it

    def test_usual_price_ignores_silly_prices(self):
        self.assertEqual(prices.usual_price([[100, 50], [1, 1]]), 100)
        self.assertEqual(prices.usual_price([[100, 20], [110, 20], [999999, 5]]), 100)
        self.assertEqual(prices.usual_price([[70, 1]]), 70)
        self.assertEqual(prices.usual_price([[10, 10], [20, 90]]), 20)      # want 20, half way is the 11th
        self.assertEqual(prices.usual_price([[10, 11], [20, 89]]), 10)

    def test_listings(self):
        got, live, kinds = prices.read_listings(
            [{"id": 1, "item": {"id": 5, "bonus_lists": [1]}, "buyout": 300, "quantity": 1, "time_left": "LONG"},
             {"id": 2, "item": {"id": 5}, "bid": 3, "quantity": 1, "time_left": "LONG"},
             {"id": 3, "item": {"id": 5, "bonus_lists": [2]}, "buyout": 200, "time_left": "SHORT"},
             {"id": 9, "item": {}, "buyout": 1}],
            [{"id": 4, "item": {"id": 6}, "quantity": 20, "unit_price": 7, "time_left": "VERY_LONG"},
             {"id": 5, "item": {"id": 6}, "quantity": 0, "unit_price": 7}])
        self.assertEqual(got, {5: [[300, 1], [200, 1]], 6: [[7, 20]]})
        self.assertEqual(live, {"1": [5, 1, 2 * H], "3": [5, 1, 0], "4": [6, 20, 12 * H]})
        self.assertEqual(kinds, {5})
        self.assertEqual(prices.summarise(got)[5], [200, 200, 2, 2])
        self.assertEqual(prices.read_listings(None, None), ({}, {}, set()))

    def test_gone(self):
        a = {"1": [5, 10, 2 * H], "2": [5, 3, 0], "3": [6, 1, 12 * H], "4": [6, 20, 12 * H]}
        b = {"4": [6, 12, 12 * H]}
        self.assertEqual(prices.gone_since(a, b, H), {5: 10, 6: 9})          # the one about to end isn't counted
        self.assertEqual(prices.gone_since(a, b, 3 * H), {6: 9})
        self.assertIsNone(prices.gone_since(a, b, 13 * H))
        self.assertIsNone(prices.gone_since(None, b, H))

    def test_history_is_trimmed_and_averaged(self):
        book, start = {"items": {}, "watched": {}}, 20000 * 86400
        for n in range(40 * 24):
            prices.add_history(book, {5: [90, 100 + n // 24, 7, 1]}, {5: 2} if n else None, 1, start + n * H)
        row, at = book["items"]["5"], start + (40 * 24 - 1) * H
        self.assertEqual(len(row["h"]), 72)
        self.assertEqual(len(row["d"]), 28)
        self.assertGreater(row["d"][0][0], at // 86400 - 28)
        self.assertEqual(len(book["watched"]), 28)
        self.assertEqual(prices.week_price(row, at), round(sum(range(132, 139)) / 7))
        self.assertEqual(prices.day_ago(row, at), 138)
        self.assertEqual(prices.sold_a_day(row, book["watched"], at), 48.0)
        prices.trim(book, at + 29 * 86400)
        self.assertEqual(book["items"], {})

    def test_sales_need_time(self):
        book = {"items": {}, "watched": {}}
        prices.add_history(book, {5: [1, 1, 1, 1]}, {5: 4}, 11, 0)
        self.assertIsNone(prices.sold_a_day(book["items"]["5"], book["watched"], 0))
        prices.add_history(book, {}, {7: 1}, 1, H)                            # sold out: 7 isn't for sale now
        self.assertEqual(prices.sold_a_day(book["items"]["5"], book["watched"], H), 8.0)
        self.assertEqual(prices.sold_a_day(book["items"]["7"], book["watched"], H), 2.0)

    def test_recipes(self):
        names = {}
        r = {"alliance_crafted_item": {"id": 1, "name": "A"}, "horde_crafted_item": {"id": 2, "name": "B"},
             "crafted_quantity": {"minimum": 2, "maximum": 4}, "reagents": [{"reagent": {"id": 9, "name": "M"}, "quantity": 3}]}
        self.assertEqual(facts.shape_recipe("P", r, names), [{"p": "P", "o": 1, "n": 2, "m": [[9, 3]], "f": "A"},
                                                             {"p": "P", "o": 2, "n": 2, "m": [[9, 3]], "f": "H"}])
        self.assertEqual(facts.shape_recipe("P", {"reagents": [], "crafted_item": {"id": 1}}, names), [])
        self.assertEqual(facts.shape_recipe("P", {"reagents": [{"reagent": {"id": 9}}, {}], "crafted_item": {"id": 1}}, names), [])
        merged = facts.merge_recipes([{"p": "P", "o": 1, "n": 1, "m": [[9, 5]]}],
                                     [{"p": "P", "o": 1, "n": 1, "m": [[9, 3]], "w": "shop"}, {"p": "P", "o": 3, "n": 1, "m": [[9, 1]], "w": "trainer"}])
        self.assertEqual([(r["o"], r["m"], r["w"]) for r in merged], [(1, [[9, 5]], "shop"), (3, [[9, 1]], "trainer")])


class Runs(unittest.TestCase):
    def setUp(self):
        self.w = World(BUILTIN, extra=30)
        self.server, url = serve(self.w)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.dir = tempfile.mkdtemp()
        self.said = []
        self.url = url
        self.feed = self.new_feed()

    def new_feed(self):
        return Feed("id", "TOPSECRET", api=self.url + "/{region}", token_url=self.url + "/token", sleep=lambda s: None)

    def go(self, **k):
        self.feed.calls = 0
        k.setdefault("now", self.w.at + 1200)
        return build.run(self.feed, self.dir + "/state", self.dir + "/out", SITE, say=self.said.append, **k)

    def read(self, name):
        return json.load(open(f"{self.dir}/out/data/{name}", encoding="utf-8"))

    def test_first_run(self):
        changed, _ = self.go()
        self.assertTrue(changed)
        index = self.read("index.json")
        self.assertEqual(len(index["houses"]), 24)                # 12 with auctions in each of 2 regions
        self.assertEqual(index["houses"]["eu-113"], {"region": "eu", "rules": "pvp", "side": "H", "at": self.w.at})
        self.assertGreater(index["nameless"], 0)
        items, house = self.read("items.json"), self.read("h/eu-113.json")
        self.assertEqual(house["at"], self.w.at)
        rows = self.w.stock["eu", 113]["rows"]
        for i, low, usual, qty, count, sold, _, _, _, _ in house["items"]:
            mine = [r for r in rows if r[1] == i]
            self.assertEqual((low, qty, count), (min(r[3] for r in mine), sum(r[2] for r in mine), len(mine)))
            self.assertLessEqual(low, usual)
            self.assertIsNone(sold)
        self.assertEqual(items["3371"][:1] + items["3371"][4:], ["Empty Vial", 4, 0])      # 20 copper for 5
        self.assertEqual(items["2320"][0], "Coarse Thread")
        self.assertEqual(items["2320"][5], 0)                     # name came with Blizzard's recipe
        self.assertEqual(items["900005"][5], 1)                   # only the older game knows it
        self.assertEqual(items["2589"][4], 0)                     # no shop sells it, whatever its shop price says
        self.assertNotIn("TOPSECRET", "".join(self.said))
        for root, _, files in os.walk(self.dir):
            for f in files:
                self.assertNotIn(b"TOPSECRET", open(os.path.join(root, f), "rb").read())

    def test_second_run_same_hour_changes_nothing(self):
        self.go()
        self.w.log.clear()
        changed, _ = self.go()
        self.assertFalse(changed)
        self.assertFalse([x for x in self.w.log if x[1].endswith("commodities")
                          and x[1].split("/")[-2] not in ("112", "115", "118")])
        self.assertLess(len(self.w.log), 60)

    def test_hours_add_up(self):
        self.go()
        for _ in range(26):
            self.w.tick()
            self.w.trouble = {("us", "/data/wow/ruleset/1/auctions/"): [500] * 5}
            self.go()
        house = self.read("h/eu-113.json")
        good = [r for r in house["items"] if r[5]]
        self.assertGreater(len(good), 20)
        self.assertTrue(any(r[6] for r in house["items"]))
        shard = self.read(f"p/eu-113/{2589 % 32}.json")["2589"]
        self.assertGreaterEqual(len(shard["h"]), 20)
        self.assertIn("us-113", self.read("index.json")["houses"])        # the region not read this time stays

    def test_trouble(self):
        self.go()
        self.w.tick()
        path = "/data/wow/ruleset/1/auctions/113"
        self.w.trouble = {("eu", path): [500, "cut", 429, 401], ("eu", "/data/wow/ruleset/1/auctions/110"): [500] * 9}
        self.go()
        self.assertEqual(self.read("h/eu-113.json")["at"], self.w.at)
        self.assertEqual(self.read("h/eu-110.json")["at"], self.w.at - H)     # keeps the older prices and their time
        self.assertTrue([s for s in self.said if s.startswith("Problem") and "110" in s])

    def test_empty_snapshot_does_not_wipe(self):
        self.go()
        self.w.tick()
        self.w.stock["eu", 113]["rows"] = self.w.stock["eu", 113]["rows"][:3]
        self.go()
        self.assertEqual(self.read("h/eu-113.json")["at"], self.w.at - H)

    def test_swapped_houses_stop_everything(self):
        self.w.houses[113] = "Alliance"
        with self.assertRaises(FeedError):
            self.go()
        self.assertTrue([s for s in self.said if "numbers changed" in s])
        self.assertFalse(os.path.exists(self.dir + "/out"))

    def test_wrong_key(self):
        self.w.secret_ok = False
        with self.assertRaises(FeedError) as e:
            self.go()
        self.assertNotIn("TOPSECRET", str(e.exception))

    def test_nothing_older_than_30_days(self):
        self.go()
        self.w.tick(1)
        self.w.trouble = {("us", "/data/wow/ruleset/1/auctions/"): [500] * 99}
        self.w.at += 31 * 86400
        self.go()
        self.assertFalse([k for k in self.read("index.json")["houses"] if k.startswith("us")])
        self.assertFalse([f for f in os.listdir(self.dir + "/state") if f.startswith("us")])
        d = self.read(f"p/eu-113/{2589 % 32}.json")["2589"]
        self.assertGreater(min(x[0] for x in d["d"]), self.w.at // 86400 - 28)
        facts_ = build.load(self.dir + "/state/facts.json.gz", None)
        self.assertGreater(min(v["t"] for v in facts_["items"].values()), self.w.at - 29 * 86400)


class WholeProgram(unittest.TestCase):
    """The program as GitHub starts it."""

    def setUp(self):
        self.w = World(BUILTIN)
        self.server, self.url = serve(self.w)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.dir = tempfile.mkdtemp()

    def start(self, *extra, key="id", secret="TOPSECRET"):
        note = self.dir + "/note"
        open(note, "w").close()
        env = {**os.environ, "BLIZZARD_ID": key, "BLIZZARD_SECRET": secret, "GITHUB_OUTPUT": note,
               "FEED_API": self.url + "/{region}", "FEED_TOKEN": self.url + "/token", "no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}
        r = subprocess.run([sys.executable, os.path.join(HERE, "..", "collector", "build.py"), "--state", self.dir + "/state",
                            "--out", self.dir + "/out", *extra], env=env, capture_output=True, text=True, timeout=100)
        self.assertNotIn("TOPSECRET", r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r, open(note).read().strip()

    def test_good_run_then_quiet_run_then_blizzard_down(self):
        r, note = self.start("--report")
        self.assertEqual((r.returncode, note), (0, "changed=yes"), r.stderr)
        self.assertIn("CHECK REPORT", r.stdout)
        self.assertIn("Recipes that differ from our checked list: 0", r.stdout)
        r, note = self.start()
        self.assertEqual((r.returncode, note), (0, "changed=no"))
        self.w.houses.clear()                                  # nothing readable, prices we hold are fresh
        self.w.houses[113] = "Alliance"
        r, note = self.start()
        self.assertEqual(r.returncode, 0)

    def test_missing_and_wrong_key_fail_loudly(self):
        r, _ = self.start(key="")
        self.assertEqual(r.returncode, 1)
        self.assertIn("missing", r.stderr)
        self.w.secret_ok = False
        r, _ = self.start()
        self.assertEqual(r.returncode, 1)
        self.assertIn("did not accept the key", r.stderr)

    def test_lost_history_is_not_overwritten(self):
        os.makedirs(self.dir + "/live/data")
        json.dump({"houses": {"eu-113": {"at": int(time.time()) - 3600}}}, open(self.dir + "/live/data/index.json", "w"))
        from functools import partial
        from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
        quiet = type("Q", (SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
        live = ThreadingHTTPServer(("127.0.0.1", 0), partial(quiet, directory=self.dir + "/live"))
        threading.Thread(target=live.serve_forever, daemon=True).start()
        self.addCleanup(live.server_close)
        self.addCleanup(live.shutdown)
        r, note = self.start("--live", f"http://127.0.0.1:{live.server_port}/")
        self.assertEqual((r.returncode, note), (0, "changed=no"))
        self.assertIn("didn't load", r.stdout)
        r, note = self.start("--live", f"http://127.0.0.1:{live.server_port}/", "--fresh")
        self.assertEqual(note, "changed=yes")


if __name__ == "__main__":
    unittest.main()

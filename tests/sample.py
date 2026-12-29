"""Makes a copy of the page filled with made-up prices, to look at.  python tests/sample.py FOLDER"""
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "collector"), HERE]
import build  # noqa: E402
from fake import World, serve  # noqa: E402
from feed import Feed  # noqa: E402

builtin = json.load(open(os.path.join(HERE, "..", "collector", "builtin.json"), encoding="utf-8"))
builtin["recipes"] = [r for r in builtin["recipes"]]
w = World(builtin, seed=11)
steps = [8] * 72 + [1] * 74
w.at = int(time.time()) - 1400 - sum(steps) * 3600
server, url = serve(w)
for i in (112, 115, 118):
    w.houses.pop(i)
keep = {110, 113, 116, 114}
build.HOUSES = {k: v for k, v in build.HOUSES.items() if k in keep}
state = tempfile.mkdtemp()
feed = Feed("a", "b", api=url + "/{region}", token_url=url + "/token", sleep=lambda s: None)
quiet = lambda *a: None  # noqa: E731
for n, step in enumerate(steps):
    w.tick(step)
    feed.calls = 0
    build.run(feed, state, sys.argv[1], os.path.join(HERE, "..", "site"), now=w.at + 60, say=quiet,
              regions=("eu", "us") if n % 40 == 0 else ("eu",))
build.run(feed, state, sys.argv[1], os.path.join(HERE, "..", "site"), now=w.at + 60, say=print)
page = os.path.join(sys.argv[1], "index.html")
html = open(page, encoding="utf-8").read()
note = '<p class="say warn">This is a test copy. Every price here is made up.</p>'
open(page, "w", encoding="utf-8").write(html.replace("</header>", "</header>\n  " + note, 1))

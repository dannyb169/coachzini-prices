"""Talks to Blizzard's official game data service. Standard library only."""
import base64
import gzip
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import Counter
from email.utils import parsedate_to_datetime

AGENT = "auction-price-page/1.0"
PER_SECOND = 40          # Blizzard allows 100 a second
MAX_CALLS = 20000        # and 36,000 an hour; one run never gets near that


class FeedError(Exception):
    pass


class BadKey(FeedError):
    """The key itself is refused: only the owner can fix that."""


class Feed:
    def __init__(self, key, secret, api=None, token_url=None, sleep=time.sleep):
        self._key, self._secret = key, secret
        self._api = api or os.environ.get("FEED_API") or "https://{region}.api.blizzard.com"
        self._token_url = token_url or os.environ.get("FEED_TOKEN") or "https://oauth.battle.net/token"
        self._token, self._token_end = None, 0
        self._lock = threading.Lock()
        self._next = 0.0
        self._sleep = sleep
        self.calls = 0
        self.answers, self.seconds = Counter(), 0.0       # for the log only

    # -- sign-in ----------------------------------------------------------
    def _sign_in(self, stale=None):
        with self._lock:
            if self._token and self._token != stale and time.time() < self._token_end - 60:
                return self._token
            pair = base64.b64encode(f"{self._key}:{self._secret}".encode()).decode()
            req = urllib.request.Request(
                self._token_url, data=b"grant_type=client_credentials",
                headers={"Authorization": "Basic " + pair, "User-Agent": AGENT,
                         "Content-Type": "application/x-www-form-urlencoded"})
            for attempt in range(4):
                try:
                    with urllib.request.urlopen(req, timeout=30) as r:
                        body = json.load(r)
                    self._token = body["access_token"]
                    self._token_end = time.time() + int(body.get("expires_in", 3600))
                    return self._token
                except urllib.error.HTTPError as e:
                    if e.code in (400, 401, 403):
                        # never print what was sent
                        raise BadKey("Blizzard did not accept the key. Check that both secrets were "
                                        "copied whole, with no spaces.") from None
                    problem = f"answer {e.code}"
                except (OSError, ValueError, KeyError, http.client.HTTPException) as e:
                    problem = type(e).__name__
                self._sleep(2 ** attempt)
            raise FeedError(f"Could not sign in to Blizzard ({problem}).")

    def _wait_turn(self):
        with self._lock:
            self.calls += 1
            if self.calls > MAX_CALLS:
                raise FeedError("Stopped: more calls than one run may make.")
            now = time.monotonic()
            at = max(now, self._next)
            self._next = at + 1 / PER_SECOND
        if at > now:
            self._sleep(at - now)

    def _note(self, what, start):
        with self._lock:
            self.answers[str(what)] += 1
            self.seconds += time.monotonic() - start

    def tally(self):
        """What came back so far, and how long an answer took on average."""
        n = sum(self.answers.values())
        return f"{n} answers {dict(self.answers)}, {self.seconds / max(1, n):.2f} s each"

    # -- reading ----------------------------------------------------------
    def get(self, region, path, namespace, since=None, locale="en_US"):
        """Returns (data, time of the snapshot in seconds or None).
        data is None when the thing does not exist (404);
        data is False when nothing is newer than `since`."""
        url = (self._api.format(region=region) + path + "?"
               + urllib.parse.urlencode({"namespace": f"{namespace}-{region}", "locale": locale}))
        stale, problem = None, "no answer"
        for attempt in range(5):
            token = self._sign_in(stale)
            self._wait_turn()
            req = urllib.request.Request(url, headers={
                "Authorization": "Bearer " + token, "Accept-Encoding": "gzip", "User-Agent": AGENT})
            start = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    stamp = _stamp(r.headers.get("Last-Modified"))
                    if since and stamp and stamp <= since:
                        return False, stamp
                    raw = r.read()
                    if r.headers.get("Content-Encoding") == "gzip":
                        raw = gzip.decompress(raw)
                    self._note("ok", start)
                return json.loads(raw), stamp
            except urllib.error.HTTPError as e:
                self._note(e.code, start)
                if e.code == 404:
                    return None, None
                if e.code == 401:
                    stale = token
                problem = f"answer {e.code}"
                if e.code in (400, 403):
                    raise FeedError(f"{path}: {problem}") from None
                wait = e.headers.get("Retry-After") if e.headers else None
                self._sleep(min(int(wait), 60) if wait and wait.isdigit() else 2 ** attempt)
            except (OSError, EOFError, ValueError, http.client.HTTPException, zlib.error) as e:  # cut off, timed out, or not JSON
                problem = type(e).__name__
                self._note(problem, start)
                self._sleep(2 ** attempt)
        raise FeedError(f"{path}: {problem}, after 5 tries")


def _stamp(header):
    try:
        return int(parsedate_to_datetime(header).timestamp()) if header else None
    except (TypeError, ValueError):
        return None

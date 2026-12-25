"""Read-only price and options comparisons. No new packages or embedded keys."""
from datetime import datetime, timezone
from functools import lru_cache
from http.client import HTTPException
from urllib.request import Request, urlopen
from pathlib import Path
import json
import math
import re
import time

PAGES = "https://samin110597-create.github.io/stock-truth-v2/"
CREDIT = "AlgoX Flow https://algoxflow.com/api (CC BY 4.0, selected fields)"
_CACHE = {}


def _read(url):
    try:
        req = Request(url, headers={"Accept": "application/json", "User-Agent": "MarketComparison/1.0"})
        with urlopen(req, timeout=6) as res:
            data = json.load(res)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError, HTTPException):
        return {}


def _number(x):
    return type(x) in (int, float) and math.isfinite(x)


def _positive(x):
    return _number(x) and x > 0


def _iso(t):
    return datetime.fromtimestamp(t, tz=timezone.utc).isoformat()


@lru_cache(maxsize=1)
def _gateway():
    base = _read(PAGES + "quant/runtime-config.json").get("apiBase")
    if isinstance(base, str) and re.fullmatch(r"https://stock-truth-data\.[a-z0-9-]+\.workers\.dev", base):
        return base
    return None


def _quote(q, symbol, now):
    if not isinstance(q, dict) or q.get("symbol") != symbol or q.get("currency") not in ("USD", None):
        return None
    stamp, price = q.get("as_of"), q.get("price")
    if not (_positive(stamp) and _positive(price) and 0 <= now-stamp <= 7*86400):
        return None
    return {"as_of": _iso(stamp), "price_usd": price, "provider": q.get("provider"),
            "status": "RECENT" if now-stamp <= 90 else "OLDER"}


def price_check(s):
    base = _gateway()
    first = _quote(_read(base + "/v1/quote?symbol=" + s), s, time.time()) if base else None
    if first and first["status"] == "RECENT":
        return first
    for kind in ("s", "e"):
        q = _read("https://api.stockanalysis.com/api/quotes/" + kind + "/" + s).get("data")
        if not isinstance(q, dict) or not _positive(q.get("ts")):
            continue
        item = _quote({"symbol": q.get("symbol", s), "price": q.get("p"), "as_of": q["ts"]/1000,
                       "currency": q.get("currency"), "provider": "Stock Analysis public quote"}, s, time.time())
        if item:
            if not first or item["as_of"] > first["as_of"]:
                return item
            break
    return first or {"status": "UNAVAILABLE"}


def options_check(s):
    # Reuse snapshots per process. Never retimestamp a cached map.
    checked, data = _CACHE.get(s, (0, {}))
    if not 0 <= time.time()-checked < 900:
        data = _read("https://algoxflow.com/api/gexmap?ticker=" + s)
        _CACHE[s] = (time.time(), data)
    unavailable = {"status": "UNAVAILABLE", "source": CREDIT}
    try:
        dt = datetime.fromisoformat(str(data.get("updated")).replace("Z", "+00:00"))
        if not dt.tzinfo:
            return unavailable
        age = time.time()-dt.timestamp()
    except (ValueError, OSError, OverflowError):
        return unavailable
    strikes = data.get("strikes")
    if (not 0 <= age <= 7*86400 or data.get("ticker") != s or data.get("proxy") or
            not _positive(data.get("spot")) or not _number(data.get("totalGex")) or
            not isinstance(strikes, list) or not any(isinstance(b, dict) and _positive(b.get("k")) and
            _number(b.get("g")) and b["g"] != 0 for b in strikes)):
        return unavailable
    levels = {k: data[k] for k in ("callWall", "putWall", "flip") if _positive(data.get(k))}
    return {"source": CREDIT, "status": "OLDER" if age > 1200 else "SNAPSHOT",
            "coverage": "partial" if data.get("truncated") else "sampled", "session_verified": False,
            "as_of": data["updated"], "map_price_usd": data["spot"], "levels_usd": levels,
            "net_gex_millions_per_one_percent": data["totalGex"]}


def compare(symbol):
    s = str(symbol).strip().upper()
    if not re.fullmatch(r"[A-Z]{1,6}", s):
        return {"symbol": s, "status": "UNSUPPORTED"}
    quote = price_check(s)
    options = options_check(s)
    result = {"symbol": s, "quote": quote, "options": options, "checked_at": _iso(time.time()),
              "use": "Reference only. Delay may vary. Keep separate from rankings and backtests."}
    levels = options.get("levels_usd")
    if levels:
        recent = quote["status"] == "RECENT" and options["status"] == "SNAPSHOT"
        price = quote["price_usd"] if recent else options["map_price_usd"]
        name = min(levels, key=lambda k: abs(levels[k]-price))
        result["closest_level"] = {"name": name, "level_usd": levels[name],
                                   "basis": "recent quote" if recent else "map snapshot",
                                   "level_minus_basis_usd": round(levels[name]-price, 4)}
    return result


def report(symbols, directory):
    records = [compare(symbol) for symbol in dict.fromkeys(symbols)]
    path = Path(directory) / datetime.now(timezone.utc).strftime("context-%Y%m%dT%H%M%S%fZ.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as out:
        json.dump(records, out, indent=2, allow_nan=False)
    return path

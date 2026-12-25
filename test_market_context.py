from unittest import TestCase, main
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import market_context as m

T = 1767628800
BASE = "https://stock-truth-data.test.workers.dev"


class ReferenceTests(TestCase):
    def setUp(self):
        m._CACHE.clear()
        m._gateway.cache_clear()
        self.g = dict(updated=m._iso(T-240), ticker="ABC", spot=100, callWall=105, putWall=98,
                      strikes=[{"k": 105, "g": 2}], totalGex=2, truncated=True)
        self.calls = []
        self.q = dict(symbol="ABC", p=104, ts=(T-30)*1000)
        self.clock = patch.object(m.time, "time", return_value=T)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.read = patch.object(m, "_read", self.source)
        self.read.start()
        self.addCleanup(self.read.stop)

    def source(self, url):
        self.calls.append(url)
        if "config" in url:
            return {"apiBase": BASE}
        if "workers.dev" in url:
            return {}
        if "stockanalysis" in url:
            return {"data": self.q}
        return self.g

    def test_fallback_and_caching(self):
        result = m.compare("abc")
        self.assertTrue(any(url.startswith(BASE) for url in self.calls))
        self.assertEqual(result["quote"]["price_usd"], 104)
        self.assertEqual(result["options"]["coverage"], "partial")
        self.assertEqual(result["closest_level"]["level_minus_basis_usd"], 1)
        m.compare("ABC")
        self.assertEqual(sum("algoxflow" in u for u in self.calls), 1)

    def test_older_quote_uses_only_map_price(self):
        self.q["ts"] = (T-500)*1000
        x = m.compare("ABC")
        self.assertEqual(x["quote"]["status"], "OLDER")
        self.assertEqual(x["closest_level"]["basis"], "map snapshot")
        self.assertEqual(x["closest_level"]["name"], "putWall")

    def test_experimental_rank_withholds_truncated_and_stale_inputs(self):
        self.g.update(strikes=[{"k":100,"g":1},{"k":101,"g":2},{"k":102,"g":-1}],chgPct=1)
        self.assertNotIn("experimental_delta",m.compare("ABC"))
        self.g["truncated"]=False
        self.assertLess(m.compare("ABC")["experimental_delta"],0)
        with TemporaryDirectory() as tmp:
            row = json.loads(m.report(["ABC"],tmp,{"ABC":80}).read_text())[0]
            self.assertLess(row["gex_research_points"],80)
        self.q["ts"]=(T-120)*1000
        self.assertNotIn("experimental_delta",m.compare("ABC"))

    def test_wrong_instrument_or_time(self):
        self.g["ticker"] = "DEF"
        self.q["ts"] = (T+10)*1000
        result = m.compare("ABC")
        self.assertNotIn("closest_level", result)
        self.assertEqual(result["quote"]["status"], "UNAVAILABLE")
        self.assertEqual(result["options"]["status"], "UNAVAILABLE")

    def test_input_and_report(self):
        self.assertEqual(m.compare("RY.TO")["status"], "UNSUPPORTED")
        self.assertFalse(self.calls)
        with TemporaryDirectory() as tmp:
            p = m.report(["ABC","ABC"], tmp)
            self.assertEqual(len(json.loads(Path(p).read_text())), 1)


if __name__ == "__main__":
    main()

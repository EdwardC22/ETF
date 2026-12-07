"""etf_dashboard 本地 Web 看板离线测试套件。"""

from __future__ import annotations

import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import etf_dashboard as ed
import etf_updater as eu


class TestEtfDashboardServer(unittest.TestCase):
    server: ed.DashboardHTTPServer
    thread: threading.Thread
    base_url: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ed.create_server(
            host="127.0.0.1",
            port=0,
            db_path=eu.DB_PATH,
            log_path=eu.LOG_PATH,
        )
        # 预热缓存
        cls.server.store.get_meta()
        cls.server.store.get_ranking_base(None, 1)
        cls.server.store.get_market_trend("ALL")

        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def _get(self, path: str) -> tuple[int, bytes]:
        req = urllib.request.Request(f"{self.base_url}{path}")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def _get_json(self, path: str) -> tuple[int, dict]:
        status, body = self._get(path)
        return status, json.loads(body.decode("utf-8"))

    def test_static_assets_and_traversal_blocked(self) -> None:
        for asset in ("/", "/styles.css", "/app.js"):
            status, body = self._get(asset)
            self.assertEqual(status, 200, asset)
            self.assertGreater(len(body), 100)

        status, _ = self._get("/../etf_updater.py")
        self.assertEqual(status, 404)

    def test_meta_endpoint(self) -> None:
        status, data = self._get_json("/api/meta")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(data["latest_date"], "20261204")
        self.assertIn("20261204", data["dates"])
        self.assertGreaterEqual(len(data["dates"]), 2000)

    def test_ranking_queries_and_filters(self) -> None:
        t0 = time.perf_counter()
        status, data = self._get_json("/api/ranking?window=1")
        elapsed_ms = (time.perf_counter() - t0) * 1000
        self.assertEqual(status, 200)
        self.assertLess(elapsed_ms, 200.0)
        self.assertGreater(data["kpi"]["total_etfs"], 0)
        items = data["items"]
        self.assertGreater(len(items), 0)
        self.assertGreaterEqual(items[0]["diff_wan"], items[1]["diff_wan"])
        self.assertEqual(len(items[0]["sparkline"]), 20)

        s_hist, hist = self._get_json("/api/ranking?date=20261204&window=1")
        self.assertEqual(s_hist, 200)
        self.assertEqual(hist["kpi"]["total_etfs"], 1722)

        # 5日连增>=3日 + 仅沪市过滤
        status, filtered = self._get_json("/api/ranking?window=5&preset=streak_in&market=1")
        self.assertEqual(status, 200)
        for item in filtered["items"]:
            self.assertEqual(item["market"], "1")
            self.assertGreaterEqual(item["streak"], 3)

        # 搜索过滤
        status, searched = self._get_json("/api/ranking?q=510300")
        self.assertEqual(status, 200)
        self.assertTrue(any(r["code"] == "510300" for r in searched["items"]))

    def test_etf_series_endpoint(self) -> None:
        status, data = self._get_json("/api/etf?market=1&code=510300&range=1Y")
        self.assertEqual(status, 200)
        self.assertEqual(data["code"], "510300")
        self.assertEqual(len(data["series"]), 250)
        self.assertIsNotNone(data["series"][-1]["ma5_yi"])
        self.assertIsNotNone(data["series"][-1]["ma20_yi"])
        pct = data["summary"]["percentile_1y"]
        self.assertGreaterEqual(pct, 0.0)
        self.assertLessEqual(pct, 100.0)

    def test_market_trend_no_2022_spike_and_fast_cache(self) -> None:
        t0 = time.perf_counter()
        status, data = self._get_json("/api/market-trend?range=ALL")
        elapsed_ms = (time.perf_counter() - t0) * 1000
        self.assertEqual(status, 200)
        self.assertLess(elapsed_ms, 200.0)
        pt_20220104 = next(
            (p for p in data["series"] if p["date"] == "20220104"), None
        )
        self.assertIsNotNone(pt_20220104)
        self.assertEqual(pt_20220104["szse_diff_yi"], 0.0)
        self.assertLess(abs(pt_20220104["total_diff_yi"]), 500.0)

    def test_status_and_invalid_params(self) -> None:
        status, data = self._get_json("/api/status")
        self.assertEqual(status, 200)
        self.assertIn("sync_runs", data)

        s1, _ = self._get_json("/api/etf?market=9&code=abc")
        self.assertEqual(s1, 400)
        s2, _ = self._get_json("/api/ranking?window=999")
        self.assertEqual(s2, 400)


if __name__ == "__main__":
    unittest.main()

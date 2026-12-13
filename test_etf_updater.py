"""etf_updater 离线单元测试（无网络请求）。"""

from __future__ import annotations

import csv
import io
import sqlite3
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import etf_dashboard as ed
import etf_updater as eu


def _build_test_xlsx(sheets_rows: list[list[str]], use_inline_on_row1: bool = False) -> bytes:
    """在内存中构造标准 OOXML .xlsx 文件，支持稀疏列与 sharedStrings / inlineStr。"""
    strings: list[str] = []
    str_idx: dict[str, int] = {}

    def intern(val: str) -> int:
        if val not in str_idx:
            str_idx[val] = len(strings)
            strings.append(val)
        return str_idx[val]

    def col_name(idx: int) -> str:
        res = ""
        n = idx + 1
        while n > 0:
            n, rem = divmod(n - 1, 26)
            res = chr(65 + rem) + res
        return res

    row_xml_parts: list[str] = []
    for r_idx, row in enumerate(sheets_rows, start=1):
        cells_xml: list[str] = []
        for c_idx, val in enumerate(row):
            if val is None or val == "":
                continue
            ref = f"{col_name(c_idx)}{r_idx}"
            if use_inline_on_row1 and r_idx == 2 and c_idx == 1:
                cells_xml.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{val}</t></is></c>'
                )
            elif isinstance(val, (int, float)):
                cells_xml.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                si = intern(str(val))
                cells_xml.append(f'<c r="{ref}" t="s"><v>{si}</v></c>')
        row_xml_parts.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    ss_items = "".join(f"<si><t>{s}</t></si>" for s in strings)
    shared_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"{ss_items}</sst>"
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml_parts)}</sheetData>'
        "</worksheet>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sharedStrings.xml", shared_xml.encode("utf-8"))
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml.encode("utf-8"))
    return buf.getvalue()


class TestExchangeParsers(unittest.TestCase):
    def test_parse_sse_payload_and_empty_day(self) -> None:
        payload = {
            "result": [
                {
                    "STAT_DATE": "2026-12-04",
                    "ETF_TYPE": "单市",
                    "SEC_CODE": "510050",
                    "SEC_NAME": "50ETF",
                    "TOT_VOL": "1646076.68",
                }
            ]
        }
        trade_date, recs = eu.parse_sse_payload(payload)
        self.assertEqual(trade_date, "20261204")
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["market"], "1")
        self.assertAlmostEqual(recs[0]["shares"], 16460766800.0, places=3)

        empty_date, empty_recs = eu.parse_sse_payload({"result": []})
        self.assertIsNone(empty_date)
        self.assertEqual(empty_recs, [])

    def test_extract_szse_latest_meta_ignores_subname(self) -> None:
        resp = [
            {
                "metadata": {
                    "subname": "2026-12-07",
                    "recordcount": 781,
                    "cols": {
                        "dqgm": "当前规模<br>（万份）<span>...</span><br>（2026-12-04）"
                    },
                }
            }
        ]
        trade_date, count = eu.extract_szse_latest_meta(resp)
        self.assertEqual(trade_date, "20261204")
        self.assertEqual(count, 781)

    def test_parse_xlsx_sparse_columns_and_unit_detection(self) -> None:
        rows = [
            ["基金代码", "基金简称", "基金类别", "投资类别", "上市日期", "当前规模(份)", "基金管理人", "基金发起人", "基金托管人", "净值"],
            ["158000", "港股通金融ETF鹏华", "ETF", "股票基金", "2026-08-26", "21,925,835", "鹏华基金", "", "", "1.0061"],
            ["159915", "创业板ETF", "ETF", "股票基金", "2011-12-09", "42,941,456,384", "易方达", "", "", "2.5120"],
        ]
        raw = _build_test_xlsx(rows, use_inline_on_row1=True)
        recs = eu.parse_szse_latest_xlsx(raw, "20261204")
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[0]["code"], "158000")
        self.assertEqual(recs[0]["name"], "港股通金融ETF鹏华")
        self.assertEqual(recs[0]["shares"], 21925835.0)
        self.assertAlmostEqual(recs[0]["nav"], 1.0061, places=4)
        self.assertEqual(recs[0]["source"], "szse_xlsx")

        # 测试 (万份) 表头乘数与非法表头抛错
        rows_wan = [
            ["基金代码", "基金简称", "当前规模(万份)", "净值"],
            ["158000", "港股通金融ETF鹏华", "2,192.58", "1.0061"],
        ]
        recs_wan = eu.parse_szse_latest_xlsx(_build_test_xlsx(rows_wan), "20261204")
        self.assertAlmostEqual(recs_wan[0]["shares"], 21925800.0, places=3)
        self.assertEqual(recs_wan[0]["source"], "szse_jjgm")

        with self.assertRaises(ValueError):
            eu.detect_share_unit_multiplier("当前规模(未知单位)")

    def test_szse_jjgm_filters_non_etf_codes(self) -> None:
        data_rows = [
            {"size_date": "2026-12-04", "fund_code": "158000", "security_short_name": "港股通金融ETF", "current_size": "2,192.58"},
            {"size_date": "2026-12-04", "fund_code": "159915", "security_short_name": "创业板ETF", "current_size": "4,294,145.64"},
            {"size_date": "2026-12-04", "fund_code": "160119", "security_short_name": "南方500LOF", "current_size": "10,000.00"},
            {"size_date": "2026-12-04", "fund_code": "180101", "security_short_name": "某REIT", "current_size": "5,000.00"},
        ]
        recs = eu.parse_szse_jjgm_json_rows(data_rows)
        self.assertEqual([r["code"] for r in recs], ["158000", "159915"])


class TestSqliteAndExporters(unittest.TestCase):
    def test_upsert_precision_and_summary_csv_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            conn = sqlite3.connect(":memory:")
            eu.init_db(conn)
            inserted = eu.upsert_records(
                conn,
                [
                    {
                        "market": "1",
                        "code": "510300",
                        "trade_date": "20261103",
                        "shares": 44587388928.0,
                        "name": "300ETF",
                        "nav": None,
                        "source": "sse_api",
                    },
                    {
                        "market": "0",
                        "code": "158000",
                        "trade_date": "20261103",
                        "shares": 29925836.0,
                        "name": "港股通金融ETF鹏华",
                        "nav": None,
                        "source": "szse_xlsx",
                    },
                ],
            )
            self.assertEqual(inserted, 2)

            # 插入高精度 szse_xlsx 记录，然后尝试用低精度 szse_jjgm 覆盖，应保留高精度值
            eu.upsert_records(
                conn,
                [
                    {
                        "market": "0",
                        "code": "158000",
                        "trade_date": "20261204",
                        "shares": 21925835.0,
                        "name": "港股通金融ETF鹏华",
                        "nav": 1.0061,
                        "source": "szse_xlsx",
                    },
                    {
                        "market": "1",
                        "code": "510300",
                        "trade_date": "20261204",
                        "shares": 45000000000.0,
                        "name": "300ETF",
                        "nav": None,
                        "source": "sse_api",
                    },
                ],
            )
            eu.upsert_records(
                conn,
                [
                    {
                        "market": "0",
                        "code": "158000",
                        "trade_date": "20261204",
                        "shares": 21925800.0,
                        "name": "",
                        "nav": None,
                        "source": "szse_jjgm",
                    }
                ],
            )
            row = conn.execute(
                "SELECT shares, source FROM etf_shares WHERE market='0' AND code='158000' AND trade_date='20261204'"
            ).fetchone()
            self.assertEqual(row, (21925835.0, "szse_xlsx"))

            daily_dir = tmp / "output" / "daily"
            csv_path = eu.export_daily_summary_csv(conn, "20261204", output_daily_dir=daily_dir)
            with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
                csv_rows = list(csv.DictReader(fh))
            self.assertEqual(len(csv_rows), 2)
            # 510300 净申购排第一
            self.assertEqual(csv_rows[0]["ETF代码"], "510300")
            self.assertEqual(csv_rows[0]["份额变动(万份)"], "41261.11")
            self.assertEqual(csv_rows[1]["ETF代码"], "158000")
            self.assertEqual(csv_rows[1]["份额变动(万份)"], "-800.00")
            self.assertEqual(csv_rows[1]["估算规模(亿元)"], "0.2206")

    def test_run_daily_partial_and_error_resilience_and_sync_manager_db_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            tmp_db = tmp / "custom_etf.db"
            tmp_out = tmp / "daily"
            tmp_log = tmp / "updater.log"

            sse_rows = [
                {
                    "market": "1",
                    "code": "510300",
                    "trade_date": "20261204",
                    "shares": 45000000000.0,
                    "name": "沪深300ETF",
                    "nav": None,
                    "source": "sse_api",
                }
            ]

            # 1. 上交所成功、深交所失败：仍保留上交所入库与 CSV 导出，且 sync_runs 记录 partial
            with mock.patch.object(eu, "fetch_sse_day", return_value=("20261204", sse_rows)), \
                 mock.patch.object(eu, "fetch_szse_latest", side_effect=RuntimeError("szse timeout")):
                with self.assertRaises(RuntimeError):
                    eu.run_daily(catchup=False, db_path=tmp_db, output_daily_dir=tmp_out)

            with eu._connect_db(tmp_db) as conn:
                saved = conn.execute(
                    "SELECT shares FROM etf_shares WHERE market='1' AND code='510300' AND trade_date='20261204'"
                ).fetchone()
                self.assertEqual(saved, (45000000000.0,))
                run_row = conn.execute(
                    "SELECT status, sse_count, szse_count FROM sync_runs ORDER BY id DESC LIMIT 1"
                ).fetchone()
                self.assertEqual(run_row, ("partial", 1, 0))
            self.assertTrue((tmp_out / "etf_summary_20261204.csv").is_file())

            # 2. 两市均失败：sync_runs 记录 error
            with mock.patch.object(eu, "fetch_sse_day", side_effect=RuntimeError("sse down")), \
                 mock.patch.object(eu, "fetch_szse_latest", side_effect=RuntimeError("szse down")):
                with self.assertRaises(RuntimeError):
                    eu.run_daily(catchup=False, db_path=tmp_db, output_daily_dir=tmp_out)

            with eu._connect_db(tmp_db) as conn:
                run_row2 = conn.execute(
                    "SELECT status, sse_count, szse_count FROM sync_runs ORDER BY id DESC LIMIT 1"
                ).fetchone()
                self.assertEqual(run_row2, ("error", 0, 0))

            # 3. SyncManager 应将 store.db_path 传给 run_daily，且即使部分失败也失效缓存
            store = ed.DashboardStore(db_path=tmp_db, log_path=tmp_log)
            self.assertEqual(store.get_meta()["latest_date"], "20261204")

            called_kwargs: dict = {}

            def fake_run_daily(**kwargs):
                called_kwargs.update(kwargs)
                with eu._connect_db(kwargs["db_path"]) as c:
                    eu.upsert_records(
                        c,
                        [
                            {
                                "market": "1",
                                "code": "510300",
                                "trade_date": "20261207",
                                "shares": 45100000000.0,
                                "name": "沪深300ETF",
                                "nav": None,
                                "source": "sse_api",
                            }
                        ],
                    )
                raise RuntimeError("partial szse fail")

            try:
                with mock.patch.object(eu, "run_daily", side_effect=fake_run_daily):
                    sm = ed.SyncManager(store)
                    started, _ = sm.start_sync(catchup=False)
                    self.assertTrue(started)
                    deadline = time.monotonic() + 5.0
                    while sm.get_state()["state"] == "running" and time.monotonic() < deadline:
                        time.sleep(0.02)
                self.assertEqual(called_kwargs.get("db_path"), tmp_db)
                self.assertEqual(sm.get_state()["state"], "error")
                self.assertEqual(store.get_meta()["latest_date"], "20261207")
            finally:
                import logging
                logger = logging.getLogger("etf_updater")
                for h in list(logger.handlers):
                    h.close()
                    logger.removeHandler(h)


if __name__ == "__main__":
    unittest.main()

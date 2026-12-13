"""个股查询应用离线单元测试与 HTTP 接口集成测试套件（无网络请求）。"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import etf_dashboard as ed
import etf_updater as eu
import stock_app as sa
import stock_data as sd


def _make_tencent_a_quote_line(
    symbol: str = "sh600519",
    name: str = "贵州茅台",
    code: str = "600519",
    price: str = "1510.00",
    prev_close: str = "1500.00",
    open_p: str = "1502.00",
) -> str:
    fields = [""] * 55
    fields[0] = "1"
    fields[1] = name
    fields[2] = code
    fields[3] = price
    fields[4] = prev_close
    fields[5] = open_p
    fields[6] = "24560"
    fields[7] = "13200"
    fields[8] = "11360"
    # 买一到买五 (9..18)
    for lvl in range(5):
        fields[9 + lvl * 2] = f"{1509.0 - lvl:.2f}"
        fields[10 + lvl * 2] = str((lvl + 1) * 10)
    # 卖一到卖五 (19..28)
    for lvl in range(5):
        fields[19 + lvl * 2] = f"{1510.5 + lvl:.2f}"
        fields[20 + lvl * 2] = str((lvl + 1) * 8)
    fields[30] = "20261211150000"
    fields[31] = "10.00"
    fields[32] = "0.67"
    fields[33] = "1518.00"
    fields[34] = "1498.00"
    fields[37] = "370850.00"
    fields[38] = "0.20"
    fields[39] = "22.50"
    fields[43] = "1.33"
    fields[44] = "18968.00"
    fields[45] = "18968.00"
    fields[46] = "8.15"
    fields[47] = "1650.00"
    fields[48] = "1350.00"
    fields[49] = "1.12"
    return f'v_{symbol}="{"~".join(fields)}";'


def _make_tencent_hk_quote_line() -> str:
    fields = [""] * 65
    fields[0] = "100"
    fields[1] = "腾讯控股"
    fields[2] = "00700"
    fields[3] = "412.60"
    fields[4] = "405.00"
    fields[5] = "406.00"
    fields[6] = "18500000"
    fields[30] = "2026-12-11 16:08:00"
    fields[31] = "7.60"
    fields[32] = "1.88"
    fields[33] = "415.00"
    fields[34] = "404.20"
    fields[37] = "7633100000"
    fields[38] = "0.20"
    fields[39] = "19.80"
    fields[43] = "2.67"
    fields[44] = "38200.00"
    fields[45] = "38500.00"
    fields[46] = "TENCENT"
    fields[48] = "482.00"
    fields[49] = "260.00"
    fields[58] = "3.92"
    return f'v_hk00700="{"~".join(fields)}";'


def _make_tencent_us_quote_line() -> str:
    fields = [""] * 55
    fields[0] = "200"
    fields[1] = "苹果"
    fields[2] = "AAPL"
    fields[3] = "238.50"
    fields[4] = "235.00"
    fields[5] = "236.10"
    fields[6] = "32000000"
    fields[30] = "2026-12-11 16:00:00"
    fields[31] = "3.50"
    fields[32] = "1.49"
    fields[33] = "239.40"
    fields[34] = "234.80"
    fields[37] = "7632000000"
    fields[39] = "36.10"
    fields[43] = "1.96"
    fields[44] = "36100.00"
    fields[45] = "36100.00"
    fields[46] = "Apple Inc."
    fields[48] = "250.00"
    fields[49] = "164.08"
    return f'v_usAAPL="{"~".join(fields)}";'


def _make_kline_rows(count: int = 80) -> list[list]:
    rows = []
    base = 100.0
    for i in range(count):
        month = 1 + (i // 28)
        day = 1 + (i % 28)
        date_s = f"2026-{month:02d}-{day:02d}"
        o = round(base + i * 0.4, 2)
        c = round(o + (0.8 if i % 3 != 0 else -0.5), 2)
        h = round(max(o, c) + 0.7, 2)
        l = round(min(o, c) - 0.6, 2)
        vol = 10000 + i * 120
        row: list = [date_s, f"{o:.2f}", f"{c:.2f}", f"{h:.2f}", f"{l:.2f}", f"{vol}"]
        if i == 10:
            # 模拟腾讯除权除息第 7 个字典元素
            row.append({"nd": "2026-01-11", "fh_sh": "10.0"})
        rows.append(row)
    return rows


class TestSymbolNormalizationAndParsers(unittest.TestCase):
    def test_normalize_symbol_variants(self) -> None:
        cases = [
            ("600519", "sh600519", "sh", "1.600519", "沪市"),
            ("SH600519", "sh600519", "sh", "1.600519", "沪市"),
            ("600519.SH", "sh600519", "sh", "1.600519", "沪市"),
            ("1.600519", "sh600519", "sh", "1.600519", "沪市"),
            ("510300", "sh510300", "sh", "1.510300", "沪ETF"),
            ("000001", "sz000001", "sz", "0.000001", "深市"),
            ("300750.sz", "sz300750", "sz", "0.300750", "深市"),
            ("159915", "sz159915", "sz", "0.159915", "深ETF"),
            ("830799", "bj830799", "bj", "0.830799", "北交所"),
            ("0.920001", "bj920001", "bj", "0.920001", "北交所"),
            ("700.HK", "hk00700", "hk", "116.00700", "港股"),
            ("00700", "hk00700", "hk", "116.00700", "港股"),
            ("116.09988", "hk09988", "hk", "116.09988", "港股"),
            ("usAAPL", "usAAPL", "us", "105.AAPL", "美股"),
            ("nvda.us", "usNVDA", "us", "105.NVDA", "美股"),
            ("NVDA", "usNVDA", "us", "105.NVDA", "美股"),
            ("USB", "usUSB", "us", "105.USB", "美股"),
            ("106.BABA", "usBABA", "us", "106.BABA", "美股"),
        ]
        for raw, sym, mkt, secid, label in cases:
            res = sd.normalize_symbol(raw)
            self.assertIsNotNone(res, raw)
            self.assertEqual(res["symbol"], sym, raw)
            self.assertEqual(res["market"], mkt, raw)
            self.assertEqual(res["secid"], secid, raw)
            self.assertEqual(res["market_label"], label, raw)

        self.assertIsNone(sd.normalize_symbol("贵州茅台"))
        self.assertIsNone(sd.normalize_symbol(""))

    def test_parse_tencent_quote_market_branches(self) -> None:
        a_canon = sd.normalize_symbol("sh600519")
        a_quote = sd.parse_tencent_quote(_make_tencent_a_quote_line(), a_canon)
        self.assertIsNotNone(a_quote)
        self.assertEqual(a_quote["name"], "贵州茅台")
        self.assertAlmostEqual(a_quote["price"], 1510.0)
        self.assertAlmostEqual(a_quote["pb"], 8.15)
        self.assertAlmostEqual(a_quote["limit_up"], 1650.0)
        self.assertEqual(len(a_quote["bids"]), 5)
        self.assertEqual(len(a_quote["asks"]), 5)

        # 集合竞价/停牌 price=0 时使用 prev_close
        pre_quote = sd.parse_tencent_quote(
            _make_tencent_a_quote_line(price="0.00", prev_close="1500.00"),
            a_canon,
        )
        self.assertAlmostEqual(pre_quote["price"], 1500.0)
        self.assertTrue(pre_quote["suspended_or_preopen"])

        # 港股：fields[46] 是英文名称而不是 PB，fields[48..49] 是 52 周高低
        hk_canon = sd.normalize_symbol("hk00700")
        hk_quote = sd.parse_tencent_quote(_make_tencent_hk_quote_line(), hk_canon)
        self.assertEqual(hk_quote["english_name"], "TENCENT")
        self.assertAlmostEqual(hk_quote["pb"], 3.92)
        self.assertAlmostEqual(hk_quote["high_52w"], 482.0)
        self.assertAlmostEqual(hk_quote["low_52w"], 260.0)
        self.assertIsNone(hk_quote["limit_up"])
        self.assertEqual(hk_quote["bids"], [])

        # 美股：fields[46] 是英文名称，PB 不可错取
        us_canon = sd.normalize_symbol("usAAPL")
        us_quote = sd.parse_tencent_quote(_make_tencent_us_quote_line(), us_canon)
        self.assertEqual(us_quote["english_name"], "Apple Inc.")
        self.assertIsNone(us_quote["pb"])
        self.assertAlmostEqual(us_quote["high_52w"], 250.0)

    def test_parse_eastmoney_quote_handles_dashes(self) -> None:
        canon = sd.normalize_symbol("sh510300")
        payload = {
            "rc": 0,
            "data": {
                "f43": 4.125,
                "f44": 4.150,
                "f45": 4.090,
                "f46": 4.100,
                "f47": 850000,
                "f48": 350625000.0,
                "f50": 1.05,
                "f51": "-",
                "f52": "-",
                "f57": "510300",
                "f58": "沪深300ETF",
                "f60": 4.080,
                "f116": 220000000000.0,
                "f117": 220000000000.0,
                "f127": "ETF基金",
                "f162": "-",
                "f167": "-",
                "f168": 0.45,
                "f169": 0.045,
                "f170": 1.10,
                "f171": 1.47,
            },
        }
        q = sd.parse_eastmoney_quote(payload, canon)
        self.assertIsNotNone(q)
        self.assertEqual(q["name"], "沪深300ETF")
        self.assertIsNone(q["limit_up"])
        self.assertIsNone(q["pe_ttm"])
        self.assertAlmostEqual(q["amount_wan"], 35062.5)
        self.assertAlmostEqual(q["total_mv_yi"], 2200.0)

    def test_parse_search_suggestions(self) -> None:
        smartbox = (
            'v_hint="sh~600519~\\u8d35\\u5dde\\u8305\\u53f0~gzmt~GP-A'
            '^us~NVDA.OQ~英伟达~ywd~GP'
            '^us~BABA.N~阿里巴巴~albb~GP'
            '^us~SPY.A~标普500~bp~ETF";'
        )
        items = sd.parse_tencent_smartbox(smartbox)
        self.assertEqual(len(items), 4)
        self.assertEqual(items[0]["symbol"], "sh600519")
        self.assertEqual(items[0]["name"], "贵州茅台")
        self.assertEqual(items[1]["symbol"], "usNVDA")
        self.assertEqual(items[1]["secid"], "105.NVDA")
        self.assertEqual(items[2]["symbol"], "usBABA")
        self.assertEqual(items[2]["secid"], "106.BABA")
        self.assertEqual(items[3]["symbol"], "usSPY")
        self.assertEqual(items[3]["secid"], "107.SPY")

        em_payload = {
            "QuotationCodeTable": {
                "Data": [
                    {
                        "Code": "00700",
                        "Name": "腾讯控股",
                        "QuoteID": "116.00700",
                        "SecurityTypeName": "港股",
                        "PinYin": "TXKG",
                    }
                ]
            }
        }
        em_items = sd.parse_eastmoney_suggest(em_payload)
        self.assertEqual(len(em_items), 1)
        self.assertEqual(em_items[0]["symbol"], "hk00700")

    def test_kline_minute_parsers_and_indicators(self) -> None:
        tc_kline = json.dumps(
            {
                "code": 0,
                "data": {"sh600519": {"qfqday": _make_kline_rows(80)}},
            }
        )
        bars = sd.parse_tencent_kline(f"kline_dayqfq={tc_kline}", "sh600519")
        self.assertEqual(len(bars), 80)

        em_kline = {
            "data": {
                "klines": [
                    "2026-12-10,1500.0,1505.0,1512.0,1495.0,21000,315000000,1.13,0.33,5.0,0.18",
                    "2026-12-11,1506.0,1510.0,1518.0,1498.0,24560,370850000,1.33,0.33,5.0,0.20",
                ]
            }
        }
        em_bars = sd.parse_eastmoney_kline(em_kline)
        self.assertEqual(len(em_bars), 2)
        self.assertAlmostEqual(em_bars[0]["amount_wan"], 31500.0)

        enriched = sd.enrich_kline_series(bars)
        self.assertEqual(enriched["summary"]["count"], 80)
        self.assertIsNone(enriched["bars"][0]["ma5"])
        self.assertIsNotNone(enriched["bars"][4]["ma5"])
        self.assertIsNone(enriched["bars"][13]["rsi14"])
        self.assertIsNotNone(enriched["bars"][14]["rsi14"])
        self.assertIsNotNone(enriched["bars"][-1]["ma60"])
        self.assertIsNotNone(enriched["bars"][-1]["macd_dif"])

        tc_min_payload = {
            "code": 0,
            "data": {
                "sh600519": {
                    "data": {
                        "date": "20261211",
                        "data": [
                            "0930 1502.00 100 15020000.0",
                            "0931 1504.00 250 37580000.0",
                        ],
                    },
                    "qt": {"sh600519": ["1", "贵州茅台", "600519", "1504.00", "1500.00"]},
                }
            },
        }
        minute = sd.parse_tencent_minute(tc_min_payload, "sh600519")
        self.assertEqual(minute["trade_date"], "2026-12-11")
        self.assertAlmostEqual(minute["prev_close"], 1500.0)
        self.assertEqual(len(minute["points"]), 2)
        self.assertAlmostEqual(minute["points"][0]["volume"], 100.0)
        self.assertAlmostEqual(minute["points"][1]["volume"], 150.0)
        self.assertAlmostEqual(minute["points"][0]["avg_price"], 1502.0, places=2)

        em_trends = sd.parse_eastmoney_trends(
            {
                "data": {
                    "preClose": 1500.0,
                    "trends": ["2026-12-11 09:30,1502.0,1502.0,1502.0,1502.0,100,15020000,1502.0"],
                }
            }
        )
        self.assertEqual(em_trends["trade_date"], "2026-12-11")
        self.assertEqual(len(em_trends["points"]), 1)

    def test_parse_fundflow_sources_and_summary(self) -> None:
        # 1. 新浪实时资金流（含全零北交所拒收）
        sina_rt = {
            "r0_in": "900000000",
            "r0_out": "700000000",
            "r0": "1600000000",
            "r1_in": "300000000",
            "r1_out": "200000000",
            "r1": "500000000",
            "r2_in": "150000000",
            "r2_out": "250000000",
            "r2": "400000000",
            "r3_in": "50000000",
            "r3_out": "100000000",
            "r3": "150000000",
        }
        parsed_sina = sd.parse_sina_realtime_fundflow(sina_rt)
        self.assertIsNotNone(parsed_sina)
        self.assertEqual(parsed_sina["source"], "sina")
        self.assertAlmostEqual(parsed_sina["main"]["buy_wan"], 120000.0)
        self.assertAlmostEqual(parsed_sina["main"]["sell_wan"], 90000.0)
        self.assertAlmostEqual(parsed_sina["main"]["net_wan"], 30000.0)
        self.assertAlmostEqual(parsed_sina["retail"]["net_wan"], -15000.0)
        self.assertAlmostEqual(parsed_sina["tiers"]["super_large"]["net_wan"], 20000.0)

        self.assertIsNone(
            sd.parse_sina_realtime_fundflow(
                {"r0_in": "0", "r0_out": "0", "r0": "0", "r1": "0", "r2": "0", "r3": "0"}
            )
        )

        # 2. 新浪历史资金流（日期升序 + 反推买卖金额）
        sina_hist_raw = [
            {
                "opendate": "2026-12-11",
                "trade": "1510.00",
                "changeratio": "0.0067",
                "r0": "2000000000",
                "r1": "1000000000",
                "r2": "600000000",
                "r3": "400000000",
                "r0_net": "200000000",
                "r1_net": "100000000",
                "r2_net": "-100000000",
                "r3_net": "-200000000",
            },
            {
                "opendate": "2026-12-10",
                "trade": "1500.00",
                "changeratio": "-0.0050",
                "r0": "1500000000",
                "r1": "500000000",
                "r2": "500000000",
                "r3": "500000000",
                "r0_net": "-100000000",
                "r1_net": "50000000",
                "r2_net": "30000000",
                "r3_net": "20000000",
            },
        ]
        sina_hist = sd.parse_sina_history_fundflow(sina_hist_raw)
        self.assertEqual([r["date"] for r in sina_hist], ["2026-12-10", "2026-12-11"])
        self.assertAlmostEqual(sina_hist[1]["main_net_wan"], 30000.0)
        self.assertAlmostEqual(sina_hist[1]["main_buy_wan"], 165000.0)
        self.assertAlmostEqual(sina_hist[1]["main_sell_wan"], 135000.0)
        self.assertAlmostEqual(sina_hist[1]["retail_net_wan"], -30000.0)
        self.assertAlmostEqual(sina_hist[1]["pct_change"], 0.67)

        # 3. 东方财富实时资金流（含高价股 f147="-" 与全短横线拒收）
        em_rt = {
            "data": {
                "f48": 3250411295.0,
                "f135": 1774526288.0,
                "f136": 1797154464.0,
                "f137": -22628176.0,
                "f138": 698218160.0,
                "f139": 697455344.0,
                "f140": 762816.0,
                "f141": 1076308128.0,
                "f142": 1099699120.0,
                "f143": -23390992.0,
                "f144": 1475885008.0,
                "f145": 1453163856.0,
                "f146": 22721152.0,
                "f147": "-",
                "f148": 92972.0,
                "f149": -92972.0,
                "f193": -0.7,
                "f194": 0.02,
                "f195": -0.72,
                "f196": 0.7,
                "f197": 0.0,
            }
        }
        parsed_em = sd.parse_eastmoney_realtime_fundflow(em_rt)
        self.assertIsNotNone(parsed_em)
        self.assertEqual(parsed_em["source"], "eastmoney")
        self.assertAlmostEqual(parsed_em["main"]["net_wan"], -2262.82)
        self.assertAlmostEqual(parsed_em["retail"]["net_wan"], 2262.82)
        self.assertAlmostEqual(parsed_em["tiers"]["small"]["buy_wan"], 0.0)
        self.assertIsNone(
            sd.parse_eastmoney_realtime_fundflow({"data": {"f135": "-", "f136": "-", "f137": "-"}})
        )

        # 4. 东方财富日级历史资金流（严格对应 f51..f63 列序）
        em_hist = sd.parse_eastmoney_history_fundflow(
            {
                "data": {
                    "klines": [
                        "2026-12-10,155544736.0,-291750.0,-155252976.0,123548256.0,31996480.0,3.52,-0.01,-3.51,2.79,0.72,1525.52,0.17"
                    ]
                }
            }
        )
        self.assertEqual(len(em_hist), 1)
        self.assertAlmostEqual(em_hist[0]["main_net_wan"], 15554.47)
        self.assertAlmostEqual(em_hist[0]["retail_net_wan"], -15554.47)
        self.assertAlmostEqual(em_hist[0]["retail_net_pct"], -3.52)
        self.assertAlmostEqual(em_hist[0]["super_large_net_wan"], 3199.65)
        self.assertAlmostEqual(em_hist[0]["large_net_wan"], 12354.83)
        self.assertIsNone(em_hist[0]["main_buy_wan"])

        # 5. 腾讯盘口大单/小单占比 s_pk（有成交额 / 无成交额）
        pk_with_amt = sd.parse_tencent_pk_fundflow('v_s_pksh600519="0.365~0.091~0.438~0.106";', amount_wan=100000.0)
        self.assertIsNotNone(pk_with_amt)
        self.assertAlmostEqual(pk_with_amt["main"]["buy_wan"], 36500.0)
        self.assertAlmostEqual(pk_with_amt["main"]["sell_wan"], 43800.0)
        self.assertAlmostEqual(pk_with_amt["main"]["net_wan"], -7300.0)
        self.assertAlmostEqual(pk_with_amt["retail"]["net_pct"], -1.5)

        pk_no_amt = sd.parse_tencent_pk_fundflow('v_s_pksh600519="0.30~0.20~0.25~0.25";', amount_wan=None)
        self.assertIsNone(pk_no_amt["main"]["buy_wan"])
        self.assertAlmostEqual(pk_no_amt["main"]["net_pct"], 5.0)

        # 6. 多日汇总统计（含融合当日实时净流）
        summary_rows = [
            {"date": f"2026-12-0{i}", "main_net_wan": val, "retail_net_wan": -val}
            for i, val in enumerate([100.0, -50.0, 200.0, 300.0, 400.0], start=1)
        ]
        summary = sd.summarize_fundflow_history(summary_rows)
        self.assertEqual(summary["days"], 5)
        self.assertAlmostEqual(summary["main_net_5d_wan"], 950.0)
        self.assertAlmostEqual(summary["retail_net_5d_wan"], -950.0)
        self.assertEqual(summary["main_inflow_days_5d"], 4)
        self.assertEqual(summary["main_streak"], 3)
        self.assertFalse(summary["includes_today"])
        self.assertEqual(summary["as_of_date"], "2026-12-05")

        summary_with_new_today = sd.summarize_fundflow_history(
            summary_rows,
            today={
                "date": "2026-12-06",
                "main": {"net_wan": -120.0},
                "retail": {"net_wan": 120.0},
            },
        )
        self.assertTrue(summary_with_new_today["includes_today"])
        self.assertEqual(summary_with_new_today["days"], 6)
        self.assertEqual(summary_with_new_today["as_of_date"], "2026-12-06")
        self.assertEqual(summary_with_new_today["main_streak"], -1)
        self.assertAlmostEqual(summary_with_new_today["main_net_5d_wan"], 730.0)

        summary_with_same_today = sd.summarize_fundflow_history(
            summary_rows,
            today={
                "date": "2026-12-05",
                "main": {"net_wan": 500.0},
                "retail": {"net_wan": -500.0},
            },
        )
        self.assertTrue(summary_with_same_today["includes_today"])
        self.assertEqual(summary_with_same_today["days"], 5)
        self.assertAlmostEqual(summary_with_same_today["main_net_5d_wan"], 1050.0)
        self.assertEqual(summary_with_same_today["main_streak"], 3)


class TestServiceAndHttpServer(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.db_path = self.tmp_path / "stock_cache.db"
        self.etf_db_path = self.tmp_path / "etf_shares.db"
        self._init_etf_db()

        self.fail_tencent = False
        self.fail_sina = False
        self.fail_eastmoney = False
        self.fail_all = False
        self.requested_urls: list[str] = []

        def mock_fetcher(url: str, headers: dict[str, str]) -> bytes:
            self.requested_urls.append(url)
            if self.fail_all:
                raise RuntimeError("mock network down")
            if "gtimg.cn" in url and self.fail_tencent:
                raise RuntimeError("mock tencent down")
            if "sina.com.cn" in url and self.fail_sina:
                raise RuntimeError("mock sina down")
            if "eastmoney.com" in url and self.fail_eastmoney:
                raise RuntimeError("mock eastmoney down")

            if "smartbox.gtimg.cn" in url:
                return 'v_hint="sh~600519~贵州茅台~gzmt~GP-A^hk~00700~腾讯控股~txkg~GP";'.encode("gbk")
            if "searchapi.eastmoney.com" in url:
                return json.dumps(
                    {
                        "QuotationCodeTable": {
                            "Data": [
                                {"Code": "600519", "Name": "贵州茅台", "QuoteID": "1.600519", "SecurityTypeName": "沪A"}
                            ]
                        }
                    }
                ).encode("utf-8")
            if "q=s_pk" in url:
                return 'v_s_pksh600519="0.365~0.091~0.438~0.106";'.encode("gbk")
            if "qt.gtimg.cn" in url:
                lines = []
                if "sh600519" in url:
                    lines.append(_make_tencent_a_quote_line("sh600519", "贵州茅台", "600519"))
                if "sh510300" in url:
                    lines.append(_make_tencent_a_quote_line("sh510300", "沪深300ETF", "510300", "4.12", "4.08", "4.10"))
                if "hk00700" in url:
                    lines.append(_make_tencent_hk_quote_line())
                if "usAAPL" in url:
                    lines.append(_make_tencent_us_quote_line())
                return "\n".join(lines).encode("gbk")
            if "MoneyFlow.ssi_ssfx_flzjtj" in url:
                return json.dumps(
                    {
                        "r0_in": "950000000",
                        "r0_out": "800000000",
                        "r0": "1800000000",
                        "r1_in": "350000000",
                        "r1_out": "280000000",
                        "r1": "650000000",
                        "r2_in": "180000000",
                        "r2_out": "290000000",
                        "r2": "470000000",
                        "r3_in": "60000000",
                        "r3_out": "170000000",
                        "r3": "230000000",
                    }
                ).encode("utf-8")
            if "MoneyFlow.ssl_qsfx_lscjfb" in url:
                return json.dumps(
                    [
                        {
                            "opendate": "2026-12-10",
                            "trade": "1500.00",
                            "changeratio": "-0.0033",
                            "r0": "1600000000",
                            "r1": "600000000",
                            "r2": "450000000",
                            "r3": "200000000",
                            "r0_net": "-80000000",
                            "r1_net": "-20000000",
                            "r2_net": "60000000",
                            "r3_net": "40000000",
                        },
                        {
                            "opendate": "2026-12-11",
                            "trade": "1510.00",
                            "changeratio": "0.0067",
                            "r0": "1800000000",
                            "r1": "650000000",
                            "r2": "470000000",
                            "r3": "230000000",
                            "r0_net": "150000000",
                            "r1_net": "70000000",
                            "r2_net": "-110000000",
                            "r3_net": "-110000000",
                        },
                    ]
                ).encode("utf-8")
            if "fflow/daykline/get" in url:
                if "secid=105.BABA" in url:
                    return json.dumps({"rc": 0, "data": None}).encode("utf-8")
                if "secid=106.BABA" in url:
                    return json.dumps(
                        {
                            "rc": 0,
                            "data": {
                                "code": "BABA",
                                "klines": [
                                    "2026-12-10,12000000.0,-4000000.0,-8000000.0,5000000.0,7000000.0,3.20,-1.05,-2.15,1.33,1.87,89.00,1.14",
                                    "2026-12-11,10000000.0,-5000000.0,-5000000.0,4000000.0,6000000.0,9.26,-4.63,-4.63,3.70,5.56,90.00,2.27",
                                ],
                            },
                        }
                    ).encode("utf-8")
                return json.dumps(
                    {
                        "rc": 0,
                        "data": {
                            "code": "600519",
                            "klines": [
                                "2026-12-10,120000000.0,-40000000.0,-80000000.0,50000000.0,70000000.0,3.20,-1.05,-2.15,1.33,1.87,1500.00,-0.33",
                                "2026-12-11,180000000.0,-70000000.0,-110000000.0,60000000.0,120000000.0,4.85,-1.88,-2.97,1.62,3.23,1510.00,0.67",
                            ],
                        },
                    }
                ).encode("utf-8")
            if "push2his.eastmoney.com/api/qt/stock/kline/get" in url:
                if "secid=105.BABA" in url:
                    return json.dumps({"rc": 0, "data": None}).encode("utf-8")
                if "secid=106.BABA" in url:
                    return json.dumps(
                        {
                            "rc": 0,
                            "data": {
                                "klines": [
                                    "2026-12-10,88.0,89.0,90.0,87.5,100000,8900000.0,2.84,1.14,1.0,0.5",
                                    "2026-12-11,89.0,90.0,91.0,88.5,120000,10800000.0,2.81,1.12,1.0,0.6",
                                ]
                            },
                        }
                    ).encode("utf-8")
            if "push2.eastmoney.com/api/qt/stock/get" in url:
                if "secid=105.BABA" in url:
                    return json.dumps({"rc": 0, "data": None}).encode("utf-8")
                if "secid=106.BABA" in url:
                    return json.dumps(
                        {
                            "rc": 0,
                            "data": {
                                "f43": 90.0,
                                "f44": 91.0,
                                "f45": 88.5,
                                "f46": 89.0,
                                "f47": 1200000,
                                "f48": 108000000.0,
                                "f50": 1.1,
                                "f57": "BABA",
                                "f58": "阿里巴巴",
                                "f60": 88.0,
                                "f116": 220000000000.0,
                                "f117": 220000000000.0,
                                "f135": 40000000.0,
                                "f136": 30000000.0,
                                "f137": 10000000.0,
                                "f138": 25000000.0,
                                "f139": 19000000.0,
                                "f140": 6000000.0,
                                "f141": 15000000.0,
                                "f142": 11000000.0,
                                "f143": 4000000.0,
                                "f144": 15000000.0,
                                "f145": 20000000.0,
                                "f146": -5000000.0,
                                "f147": 5000000.0,
                                "f148": 10000000.0,
                                "f149": -5000000.0,
                                "f162": 15.0,
                                "f167": 2.1,
                                "f168": 0.6,
                                "f169": 2.0,
                                "f170": 2.27,
                                "f171": 2.84,
                                "f193": 9.26,
                                "f194": 5.56,
                                "f195": 3.70,
                                "f196": -4.63,
                                "f197": -4.63,
                            },
                        }
                    ).encode("utf-8")
                return json.dumps(
                    {
                        "rc": 0,
                        "data": {
                            "f43": 1511.0,
                            "f44": 1520.0,
                            "f45": 1498.0,
                            "f46": 1502.0,
                            "f47": 25000,
                            "f48": 3777500000.0,
                            "f50": 1.15,
                            "f51": 1650.0,
                            "f52": 1350.0,
                            "f57": "600519",
                            "f58": "贵州茅台",
                            "f60": 1500.0,
                            "f116": 1898000000000.0,
                            "f117": 1898000000000.0,
                            "f127": "酿酒行业",
                            "f135": 1400000000.0,
                            "f136": 1220000000.0,
                            "f137": 180000000.0,
                            "f138": 800000000.0,
                            "f139": 680000000.0,
                            "f140": 120000000.0,
                            "f141": 600000000.0,
                            "f142": 540000000.0,
                            "f143": 60000000.0,
                            "f144": 500000000.0,
                            "f145": 610000000.0,
                            "f146": -110000000.0,
                            "f147": 120000000.0,
                            "f148": 190000000.0,
                            "f149": -70000000.0,
                            "f162": 22.6,
                            "f167": 8.2,
                            "f168": 0.21,
                            "f169": 11.0,
                            "f170": 0.73,
                            "f171": 1.47,
                            "f193": 4.76,
                            "f194": 3.17,
                            "f195": 1.59,
                            "f196": -2.91,
                            "f197": -1.85,
                        },
                    }
                ).encode("utf-8")
            if "fqkline/get" in url:
                return json.dumps(
                    {"code": 0, "data": {"sh600519": {"qfqday": _make_kline_rows(80)}}}
                ).encode("utf-8")
            if "minute/query" in url:
                return json.dumps(
                    {
                        "code": 0,
                        "data": {
                            "sh600519": {
                                "data": {
                                    "date": "20261211",
                                    "data": [
                                        "0930 1502.00 100 15020000.0",
                                        "0931 1505.00 260 39100000.0",
                                    ],
                                },
                                "qt": {"sh600519": ["1", "贵州茅台", "600519", "1505.00", "1500.00"]},
                            }
                        },
                    }
                ).encode("utf-8")
            raise RuntimeError(f"unexpected mock url: {url}")

        self.service = sd.StockDataService(
            db_path=self.db_path,
            etf_db_path=self.etf_db_path,
            http_fetcher=mock_fetcher,
            quote_ttl=0,
            kline_ttl=0,
            fundflow_ttl=0,
        )
        self.server = sa.create_server(host="127.0.0.1", port=0, service=self.service)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp_dir.cleanup()

    def _init_etf_db(self) -> None:
        with contextlib.closing(sqlite3.connect(self.etf_db_path)) as conn:
            eu.init_db(conn)
            eu.upsert_records(
                conn,
                [
                    {
                        "market": "1",
                        "code": "510300",
                        "trade_date": "20261210",
                        "shares": 45000000000.0,
                        "name": "沪深300ETF",
                        "nav": 4.08,
                        "source": "sse_api",
                    },
                    {
                        "market": "1",
                        "code": "510300",
                        "trade_date": "20261211",
                        "shares": 45500000000.0,
                        "name": "沪深300ETF",
                        "nav": 4.12,
                        "source": "sse_api",
                    },
                ],
            )

    def _req(self, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, bytes]:
        status, _, raw = self._req_full(path, method=method, body=body)
        return status, raw

    def _req_full(
        self, path: str, method: str = "GET", body: dict | None = None
    ) -> tuple[int, dict[str, str], bytes]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return resp.status, hdrs, resp.read()
        except urllib.error.HTTPError as exc:
            try:
                hdrs = {k.lower(): v for k, v in exc.headers.items()}
                return exc.code, hdrs, exc.read()
            finally:
                exc.close()

    def _req_json(self, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
        status, raw = self._req(path, method=method, body=body)
        return status, json.loads(raw.decode("utf-8"))

    def test_failover_and_stale_cache(self) -> None:
        # 1. 腾讯成功
        q1 = self.service.get_quote("600519")
        self.assertEqual(q1["source"], "tencent")
        self.assertFalse(q1["stale"])

        # 2. 腾讯失败 -> 自动切换东财
        self.fail_tencent = True
        q2 = self.service.get_quote("600519")
        self.assertEqual(q2["source"], "eastmoney")
        self.assertFalse(q2["stale"])
        self.assertEqual(q2["industry"], "酿酒行业")

        # 3. 全部失败 -> 回退本地缓存并标记 stale=True
        self.fail_all = True
        q3 = self.service.get_quote("600519")
        self.assertTrue(q3["stale"])
        self.assertTrue(q3["cached"])
        self.assertEqual(q3["code"], "600519")

    def test_etf_shares_cross_link_and_cli_format(self) -> None:
        q = self.service.get_quote("510300")
        self.assertIsNotNone(q["etf_shares_summary"])
        self.assertAlmostEqual(q["etf_shares_summary"]["latest_shares_yi"], 455.0)
        self.assertAlmostEqual(q["etf_shares_summary"]["diff_1d_wan"], 50000.0)
        self.assertEqual(q["etf_shares_summary"]["streak"], 1)

        cli_text = sa.format_cli_quote(q)
        self.assertIn("510300", cli_text)
        self.assertIn("本地ETF份额(20261211)", cli_text)

    def test_http_static_and_api_endpoints(self) -> None:
        for asset in ("/", "/styles.css", "/app.js"):
            status, hdrs, body = self._req_full(asset)
            self.assertEqual(status, 200, asset)
            self.assertGreater(len(body), 100)
            if asset == "/":
                self.assertIn('<div id="app"></div>', body.decode("utf-8"))
            if asset == "/app.js":
                self.assertIn("application/javascript", hdrs.get("content-type", ""))

        status, _ = self._req("/../etf_updater.py")
        self.assertEqual(status, 404)
        status_assets, _ = self._req("/assets/../../stock_app.py")
        self.assertEqual(status_assets, 404)

        s_pop, pop = self._req_json("/api/popular")
        self.assertEqual(s_pop, 200)
        self.assertGreaterEqual(len(pop["items"]), 10)

        s_search, search_res = self._req_json("/api/search?q=" + urllib.parse.quote("贵州"))
        self.assertEqual(s_search, 200)
        self.assertEqual(search_res["items"][0]["symbol"], "sh600519")

        # 支持通过中文名称直接查单只股票
        s_q, q_res = self._req_json("/api/stock/quote?symbol=" + urllib.parse.quote("贵州茅台"))
        self.assertEqual(s_q, 200)
        self.assertEqual(q_res["symbol"], "sh600519")

        s_k, k_res = self._req_json("/api/stock/kline?symbol=600519&period=day&adjust=qfq&count=80")
        self.assertEqual(s_k, 200)
        self.assertEqual(k_res["summary"]["count"], 80)

        s_i, i_res = self._req_json("/api/stock/intraday?symbol=600519")
        self.assertEqual(s_i, 200)
        self.assertEqual(len(i_res["points"]), 2)

        # 自选股增删查
        s_add, add_res = self._req_json("/api/watchlist", method="POST", body={"symbol": "600519"})
        self.assertEqual(s_add, 201)
        self.assertEqual(add_res["symbol"], "sh600519")

        s_wl, wl_res = self._req_json("/api/watchlist?quotes=1")
        self.assertEqual(s_wl, 200)
        self.assertEqual(len(wl_res["items"]), 1)
        self.assertAlmostEqual(wl_res["items"][0]["price"], 1510.0)

        s_del, del_res = self._req_json("/api/watchlist?symbol=600519", method="DELETE")
        self.assertEqual(s_del, 200)
        self.assertTrue(del_res["deleted"])

        # 查询历史与清空
        s_hist, hist_res = self._req_json("/api/history")
        self.assertEqual(s_hist, 200)
        self.assertEqual(hist_res["items"][0]["symbol"], "sh600519")

        s_clr, _ = self._req_json("/api/history", method="DELETE")
        self.assertEqual(s_clr, 200)
        _, hist_after = self._req_json("/api/history")
        self.assertEqual(hist_after["items"], [])

        # 参数校验
        s_bad1, _ = self._req_json("/api/stock/kline?symbol=600519&period=bad")
        self.assertEqual(s_bad1, 400)
        s_bad2, _ = self._req_json("/api/stock/kline?symbol=600519&count=99999")
        self.assertEqual(s_bad2, 400)
        s_bad3, _ = self._req_json("/api/stock/quote")
        self.assertEqual(s_bad3, 400)

    def test_fundflow_failover_and_stale_cache(self) -> None:
        # 1. 新浪主源成功
        ff1 = self.service.get_fund_flow("600519", days=10)
        self.assertTrue(ff1["available"])
        self.assertFalse(ff1["stale"])
        self.assertEqual(ff1["today"]["source"], "sina")
        self.assertEqual(len(ff1["history"]), 2)
        self.assertAlmostEqual(ff1["today"]["main"]["net_wan"], 22000.0)

        # 2. 新浪失败 -> 自动切换东财
        self.fail_sina = True
        ff2 = self.service.get_fund_flow("600519", days=10)
        self.assertTrue(ff2["available"])
        self.assertEqual(ff2["today"]["source"], "eastmoney")
        self.assertAlmostEqual(ff2["today"]["main"]["net_wan"], 18000.0)
        self.assertEqual(len(ff2["history"]), 2)

        # 3. 新浪与东财均失败 -> 切换腾讯盘口 s_pk 估算
        self.fail_eastmoney = True
        ff3 = self.service.get_fund_flow("600519", days=10)
        self.assertTrue(ff3["available"])
        self.assertEqual(ff3["today"]["source"], "tencent_pk")
        self.assertIsNotNone(ff3["today"]["pk_ratios"])

        # 4. 全部网络失败 -> 回退本地 SQLite 缓存并标记 stale=True
        self.fail_all = True
        ff4 = self.service.get_fund_flow("600519", days=10)
        self.assertTrue(ff4["available"])
        self.assertTrue(ff4["cached"])
        self.assertTrue(ff4["stale"])

    def test_http_fundflow_endpoint_and_cli(self) -> None:
        s_ff, ff_res = self._req_json("/api/stock/fundflow?symbol=600519&days=10")
        self.assertEqual(s_ff, 200)
        self.assertTrue(ff_res["available"])
        self.assertIn("main", ff_res["today"])
        self.assertIn("retail", ff_res["today"])
        self.assertIn("tiers", ff_res["today"])
        self.assertIn("summary", ff_res)

        s_bad1, _ = self._req_json("/api/stock/fundflow?symbol=600519&days=999")
        self.assertEqual(s_bad1, 400)
        s_bad2, _ = self._req_json("/api/stock/fundflow?symbol=600519&days=bad")
        self.assertEqual(s_bad2, 400)
        s_bad3, _ = self._req_json("/api/stock/fundflow")
        self.assertEqual(s_bad3, 400)

        q = self.service.get_quote("600519")
        cli_text = sa.format_cli_quote(q, fund_flow=ff_res)
        self.assertIn("主力买卖:", cli_text)
        self.assertIn("散户买卖:", cli_text)

    def test_etf_dashboard_vue_bundle_and_traversal(self) -> None:
        for route, (fpath, _) in ed.STATIC_ROUTES.items():
            self.assertTrue(fpath.is_file(), f"Missing ETF static asset for {route}: {fpath}")
        index_html = ed.STATIC_ROUTES["/"][0].read_text(encoding="utf-8")
        self.assertIn('<div id="app"></div>', index_html)
        self.assertIsNone(ed._resolve_asset_file("/assets/../../etf_updater.py"))

        etf_srv = ed.create_server(
            host="127.0.0.1",
            port=0,
            db_path=self.tmp_path / "missing_etf.db",
            log_path=self.tmp_path / "missing_etf.log",
        )
        t = threading.Thread(target=etf_srv.serve_forever, daemon=True)
        t.start()
        try:
            url = f"http://127.0.0.1:{etf_srv.server_port}"
            with urllib.request.urlopen(f"{url}/app.js", timeout=10) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("application/javascript", resp.headers.get("Content-Type", ""))
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{url}/assets/../../etf_updater.py", timeout=10)
            try:
                self.assertEqual(ctx.exception.code, 404)
            finally:
                ctx.exception.close()
        finally:
            etf_srv.shutdown()
            etf_srv.server_close()

    def test_watchlist_no_bleed_and_cache_fallback(self) -> None:
        self.service.add_watchlist("600519")
        self.service.add_watchlist("usMISSING", name="未知美股")

        # 腾讯批量返回中仅含 sh600519 时，usMISSING 绝不可串用 sh600519 价格
        wl = self.service.list_watchlist(with_quotes=True)
        by_sym = {item["symbol"]: item for item in wl}
        self.assertAlmostEqual(by_sym["sh600519"]["price"], 1510.0)
        self.assertIsNone(by_sym["usMISSING"]["price"])

        # 向本地 quote_cache 写入 usMISSING 缓存后，批量失败/缺失时应自动回退本地缓存
        with self.service._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO quote_cache (symbol, payload_json, updated_at) VALUES (?, ?, ?)",
                (
                    "usMISSING",
                    json.dumps(
                        {
                            "symbol": "usMISSING",
                            "name": "缓存美股",
                            "price": 88.5,
                            "pct_change": 1.25,
                            "change": 1.1,
                        },
                        ensure_ascii=False,
                    ),
                    "2026-12-11T15:00:00",
                ),
            )
            conn.commit()

        self.fail_tencent = True
        wl_cached = self.service.list_watchlist(with_quotes=True)
        by_sym_cached = {item["symbol"]: item for item in wl_cached}
        self.assertAlmostEqual(by_sym_cached["usMISSING"]["price"], 88.5)
        self.assertAlmostEqual(by_sym_cached["usMISSING"]["pct_change"], 1.25)
        self.assertAlmostEqual(by_sym_cached["sh600519"]["price"], 1510.0)

    def test_us_nyse_secid_auto_probe_and_cache(self) -> None:
        self.fail_tencent = True
        q = self.service.get_quote("BABA")
        self.assertEqual(q["source"], "eastmoney")
        self.assertEqual(q["secid"], "106.BABA")
        self.assertAlmostEqual(q["price"], 90.0)

        # 已缓存 106.BABA 后，后续 K 线与资金流应直连 106.BABA，不再重复试探 105.BABA
        self.requested_urls.clear()
        kline = self.service.get_kline("BABA")
        self.assertEqual(kline["source"], "eastmoney")
        self.assertEqual(kline["summary"]["count"], 2)
        ff = self.service.get_fund_flow("BABA", days=10)
        self.assertTrue(ff["available"])
        self.assertAlmostEqual(ff["today"]["main"]["net_wan"], 1000.0)
        self.assertFalse(any("secid=105.BABA" in u for u in self.requested_urls))
        self.assertTrue(any("secid=106.BABA" in u for u in self.requested_urls))


if __name__ == "__main__":
    unittest.main()

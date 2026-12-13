"""本地 ETF 份额与资金流向 Web 看板服务端（纯 Python 3.13 标准库）。"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import logging
import mimetypes
import re
import sqlite3
import sys
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import etf_updater as eu

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "frontend" / "dist" / "etf"
DEFAULT_DB_PATH = eu.DB_PATH
DEFAULT_LOG_PATH = eu.LOG_PATH

VALID_WINDOWS = {1, 5, 10, 20, 60}
VALID_ETF_RANGES = {"1M": 22, "3M": 66, "6M": 132, "1Y": 250, "3Y": 750, "ALL": None}
VALID_MARKET_RANGES = {"3M": 66, "6M": 132, "1Y": 250, "3Y": 750, "ALL": None}
VALID_PRESETS = {"all", "inflow", "outflow", "streak_in", "streak_out", "large", "mover"}
VALID_SORTS = {"diff_wan", "pct_change", "shares_yi", "streak", "scale_yi", "code"}

STATIC_ROUTES: dict[str, tuple[Path, str]] = {
    "/": (WEB_DIR / "index.html", "text/html; charset=utf-8"),
    "/index.html": (WEB_DIR / "index.html", "text/html; charset=utf-8"),
    "/styles.css": (WEB_DIR / "styles.css", "text/css; charset=utf-8"),
    "/app.js": (WEB_DIR / "app.js", "application/javascript; charset=utf-8"),
}

ASSET_CONTENT_TYPES: dict[str, str] = {
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
    ".woff2": "font/woff2",
}


def _resolve_asset_file(request_path: str) -> tuple[Path, str] | None:
    """安全解析 /assets/ 下的 Vite 静态资源，严防路径穿越。"""
    if not request_path.startswith("/assets/"):
        return None
    rel = request_path[len("/assets/"):].lstrip("/")
    if not rel:
        return None
    assets_root = (WEB_DIR / "assets").resolve()
    try:
        candidate = (assets_root / rel).resolve()
    except OSError:
        return None
    if not candidate.is_relative_to(assets_root) or not candidate.is_file():
        return None
    ctype = ASSET_CONTENT_TYPES.get(candidate.suffix.lower(), "application/octet-stream")
    return candidate, ctype


def _compute_streak(series: list[tuple[str, float]]) -> int:
    """计算末尾连续净申购（正数）或连续净赎回（负数）交易日数。"""
    if len(series) < 2:
        return 0
    last_diff = series[-1][1] - series[-2][1]
    if abs(last_diff) <= 1e-6:
        return 0
    sign = 1 if last_diff > 0 else -1
    streak = 1
    for i in range(len(series) - 2, 0, -1):
        d = series[i][1] - series[i - 1][1]
        if sign > 0 and d > 1e-6:
            streak += 1
        elif sign < 0 and d < -1e-6:
            streak += 1
        else:
            break
    return streak * sign


class DashboardStore:
    """带 WAL 感知缓存的 SQLite 分析查询层。"""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH, log_path: Path = DEFAULT_LOG_PATH) -> None:
        self.db_path = Path(db_path)
        self.log_path = Path(log_path)
        self._lock = threading.RLock()
        self._cached_version: tuple[int, int, int, int] | None = None
        self._force_invalidated = True
        self._meta_cache: dict[str, Any] | None = None
        self._names_cache: dict[tuple[str, str], str] | None = None
        self._ranking_cache: dict[tuple[str, int], dict[str, Any]] = {}
        self._market_trend_cache: list[dict[str, Any]] | None = None

    def _db_version(self) -> tuple[int, int, int, int]:
        db_stat = self.db_path.stat() if self.db_path.exists() else None
        wal_path = self.db_path.with_name(self.db_path.name + "-wal")
        wal_stat = wal_path.stat() if wal_path.exists() else None
        return (
            db_stat.st_mtime_ns if db_stat else 0,
            db_stat.st_size if db_stat else 0,
            wal_stat.st_mtime_ns if wal_stat else 0,
            wal_stat.st_size if wal_stat else 0,
        )

    def _ensure_fresh_cache(self) -> None:
        with self._lock:
            ver = self._db_version()
            if self._force_invalidated or ver != self._cached_version:
                self._meta_cache = None
                self._names_cache = None
                self._ranking_cache.clear()
                self._market_trend_cache = None
                self._cached_version = ver
                self._force_invalidated = False

    def invalidate(self) -> None:
        with self._lock:
            self._force_invalidated = True
            self._meta_cache = None
            self._names_cache = None
            self._ranking_cache.clear()
            self._market_trend_cache = None

    def _connect(self) -> contextlib.AbstractContextManager[sqlite3.Connection]:
        if not self.db_path.exists():
            raise FileNotFoundError(f"数据库不存在: {self.db_path}")
        return contextlib.closing(sqlite3.connect(self.db_path, timeout=15))

    def get_meta(self) -> dict[str, Any]:
        self._ensure_fresh_cache()
        with self._lock:
            if self._meta_cache is not None:
                return self._meta_cache

        with self._connect() as conn:
            dates = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT trade_date FROM etf_shares ORDER BY trade_date DESC"
                )
            ]
            market_rows = conn.execute(
                """
                SELECT market, COUNT(*), COUNT(DISTINCT code), MIN(trade_date), MAX(trade_date)
                FROM etf_shares NOT INDEXED
                GROUP BY market
                ORDER BY market
                """
            ).fetchall()

        total_rows = sum(r[1] for r in market_rows)
        unique_etfs = sum(r[2] for r in market_rows)
        markets = {}
        for mkt, cnt, uniq, min_d, max_d in market_rows:
            markets[mkt] = {
                "label": "沪市" if mkt == "1" else "深市",
                "rows": cnt,
                "unique_etfs": uniq,
                "min_date": min_d,
                "max_date": max_d,
            }

        meta = {
            "latest_date": dates[0] if dates else None,
            "dates": dates,
            "total_rows": total_rows,
            "unique_etfs": unique_etfs,
            "markets": markets,
        }
        with self._lock:
            self._meta_cache = meta
        return meta

    def get_etf_names(self) -> dict[tuple[str, str], str]:
        self._ensure_fresh_cache()
        with self._lock:
            if self._names_cache is not None:
                return self._names_cache

        latest_map: dict[tuple[str, str], tuple[str, str]] = {}
        with self._connect() as conn:
            cursor = conn.execute(
                """
                SELECT market, code, trade_date, name
                FROM etf_shares NOT INDEXED
                WHERE name IS NOT NULL AND name != ''
                """
            )
            for mkt, code, td, name in cursor:
                key = (mkt, code)
                prev = latest_map.get(key)
                if prev is None or td > prev[0]:
                    latest_map[key] = (td, name)

        names = {k: v[1] for k, v in latest_map.items()}
        with self._lock:
            self._names_cache = names
        return names

    def get_ranking_base(self, trade_date: str | None, window: int) -> dict[str, Any]:
        if window not in VALID_WINDOWS:
            raise ValueError(f"不支持的周期参数 window={window}")
        meta = self.get_meta()
        dates: list[str] = meta["dates"]
        if not dates:
            raise ValueError("数据库中没有交易日数据")
        target_date = trade_date or dates[0]
        if target_date not in dates:
            raise ValueError(f"未找到交易日: {target_date}")

        self._ensure_fresh_cache()
        cache_key = (target_date, window)
        with self._lock:
            cached = self._ranking_cache.get(cache_key)
            if cached is not None:
                return cached

        names_map = self.get_etf_names()
        idx = dates.index(target_date)
        recent_slice = list(reversed(dates[idx : idx + 21]))
        recent_start = recent_slice[0]
        lookback_date = dates[idx + window] if (idx + window < len(dates)) else None

        with self._connect() as conn:
            cur_rows = conn.execute(
                """
                SELECT market, code, shares, name, nav
                FROM etf_shares
                WHERE trade_date = ?
                """,
                (target_date,),
            ).fetchall()

            hist_rows = conn.execute(
                """
                SELECT market, code, trade_date, shares
                FROM etf_shares
                WHERE trade_date >= ? AND trade_date <= ?
                ORDER BY market, code, trade_date
                """,
                (recent_start, target_date),
            ).fetchall()

            lookback_map: dict[tuple[str, str], float] = {}
            if window > 1 and lookback_date:
                for mkt, code, shares in conn.execute(
                    "SELECT market, code, shares FROM etf_shares WHERE trade_date = ?",
                    (lookback_date,),
                ):
                    lookback_map[(mkt, code)] = shares

            series_by_etf: dict[tuple[str, str], list[tuple[str, float]]] = {}
            for mkt, code, td, shares in hist_rows:
                series_by_etf.setdefault((mkt, code), []).append((td, shares))

            items: list[dict[str, Any]] = []
            sse_count = 0
            szse_count = 0
            total_shares = 0.0
            total_diff_shares = 0.0
            inflow_count = 0
            outflow_count = 0
            flat_count = 0
            streak_in_3plus = 0
            streak_out_3plus = 0

            for mkt, code, shares, row_name, nav in cur_rows:
                if mkt == "1":
                    sse_count += 1
                else:
                    szse_count += 1
                total_shares += shares

                key = (mkt, code)
                series = series_by_etf.get(key, [(target_date, shares)])
                streak = _compute_streak(series)
                if streak >= 3:
                    streak_in_3plus += 1
                elif streak <= -3:
                    streak_out_3plus += 1

                sparkline = [round(s / 1e8, 3) for _, s in series[-20:]]

                prev_shares: float | None = None
                if window == 1:
                    if len(series) >= 2:
                        prev_shares = series[-2][1]
                    else:
                        row_p = conn.execute(
                            """
                            SELECT shares FROM etf_shares
                            WHERE market = ? AND code = ? AND trade_date < ?
                            ORDER BY trade_date DESC LIMIT 1
                            """,
                            (mkt, code, target_date),
                        ).fetchone()
                        if row_p is not None:
                            prev_shares = row_p[0]
                elif lookback_date:
                    prev_shares = lookback_map.get(key)

                diff_wan: float | None = None
                pct_change: float | None = None
                if prev_shares is not None:
                    diff_s = shares - prev_shares
                    total_diff_shares += diff_s
                    diff_wan = round(diff_s / 10000.0, 2)
                    if prev_shares > 0:
                        pct_change = round((diff_s / prev_shares) * 100.0, 2)
                    if diff_wan > 0.001:
                        inflow_count += 1
                    elif diff_wan < -0.001:
                        outflow_count += 1
                    else:
                        flat_count += 1
                else:
                    flat_count += 1

                etf_name = (row_name or "").strip() or names_map.get(key, "")
                scale_yi = (
                    round(shares * nav / 1e8, 4) if (nav is not None and nav > 0) else None
                )
                items.append(
                    {
                        "market": mkt,
                        "market_label": "沪市" if mkt == "1" else "深市",
                        "code": code,
                        "name": etf_name,
                        "shares": shares,
                        "shares_yi": round(shares / 1e8, 3),
                        "diff_wan": diff_wan,
                        "pct_change": pct_change,
                        "streak": streak,
                        "nav": round(nav, 4) if nav is not None else None,
                        "scale_yi": scale_yi,
                        "sparkline": sparkline,
                    }
                )

        with_diff = [r for r in items if r["diff_wan"] is not None]
        top_inflows = [
            {
                "market": r["market"],
                "market_label": r["market_label"],
                "code": r["code"],
                "name": r["name"],
                "diff_wan": r["diff_wan"],
                "pct_change": r["pct_change"],
                "shares_yi": r["shares_yi"],
            }
            for r in sorted(with_diff, key=lambda x: x["diff_wan"], reverse=True)[:15]
            if r["diff_wan"] > 0
        ]
        top_outflows = [
            {
                "market": r["market"],
                "market_label": r["market_label"],
                "code": r["code"],
                "name": r["name"],
                "diff_wan": r["diff_wan"],
                "pct_change": r["pct_change"],
                "shares_yi": r["shares_yi"],
            }
            for r in sorted(with_diff, key=lambda x: x["diff_wan"])[:15]
            if r["diff_wan"] < 0
        ]

        base = {
            "trade_date": target_date,
            "window": window,
            "lookback_date": lookback_date,
            "kpi": {
                "total_etfs": len(items),
                "sse_count": sse_count,
                "szse_count": szse_count,
                "total_shares_yi": round(total_shares / 1e8, 2),
                "total_diff_yi": round(total_diff_shares / 1e8, 2),
                "inflow_count": inflow_count,
                "outflow_count": outflow_count,
                "flat_count": flat_count,
                "streak_in_3plus": streak_in_3plus,
                "streak_out_3plus": streak_out_3plus,
            },
            "top_inflows": top_inflows,
            "top_outflows": top_outflows,
            "rows": items,
        }
        with self._lock:
            self._ranking_cache[cache_key] = base
        return base

    def query_ranking(
        self,
        trade_date: str | None = None,
        window: int = 1,
        market: str = "all",
        preset: str = "all",
        q: str = "",
        sort: str = "diff_wan",
        order: str = "desc",
        limit: int = 300,
    ) -> dict[str, Any]:
        if market not in ("all", "0", "1"):
            raise ValueError(f"无效 market 参数: {market}")
        if preset not in VALID_PRESETS:
            raise ValueError(f"无效 preset 参数: {preset}")
        if sort not in VALID_SORTS:
            raise ValueError(f"无效 sort 参数: {sort}")
        if order not in ("asc", "desc"):
            raise ValueError(f"无效 order 参数: {order}")

        base = self.get_ranking_base(trade_date, window)
        rows = base["rows"]

        filtered = []
        kw = q.strip().lower()
        for r in rows:
            if market != "all" and r["market"] != market:
                continue
            if kw and kw not in r["code"].lower() and kw not in r["name"].lower():
                continue
            if preset == "inflow" and not (r["diff_wan"] is not None and r["diff_wan"] > 0):
                continue
            if preset == "outflow" and not (r["diff_wan"] is not None and r["diff_wan"] < 0):
                continue
            if preset == "streak_in" and r["streak"] < 3:
                continue
            if preset == "streak_out" and r["streak"] > -3:
                continue
            if preset == "large" and r["shares_yi"] < 50.0:
                continue
            if preset == "mover" and not (
                r["pct_change"] is not None and abs(r["pct_change"]) >= 5.0
            ):
                continue
            filtered.append(r)

        reverse = order == "desc"

        if sort == "code":
            filtered.sort(key=lambda x: x["code"], reverse=reverse)
        else:
            filtered.sort(
                key=lambda x: (
                    1 if x.get(sort) is None else 0,
                    -(x.get(sort) or 0) if reverse else (x.get(sort) or 0),
                    x["market"],
                    x["code"],
                )
            )

        total_filtered = len(filtered)
        if limit > 0:
            filtered = filtered[:limit]

        return {
            "trade_date": base["trade_date"],
            "window": base["window"],
            "lookback_date": base["lookback_date"],
            "kpi": base["kpi"],
            "top_inflows": base["top_inflows"],
            "top_outflows": base["top_outflows"],
            "total_filtered": total_filtered,
            "items": filtered,
        }

    def get_etf_series(self, market: str, code: str, range_key: str = "1Y") -> dict[str, Any] | None:
        if market not in ("0", "1"):
            raise ValueError(f"无效 market 参数: {market}")
        if not re.fullmatch(r"\d{6}", code.strip()):
            raise ValueError(f"无效 ETF 代码: {code}")
        if range_key not in VALID_ETF_RANGES:
            raise ValueError(f"无效 range 参数: {range_key}")

        clean_code = code.strip()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT trade_date, shares, name, nav
                FROM etf_shares
                WHERE market = ? AND code = ?
                ORDER BY trade_date
                """,
                (market, clean_code),
            ).fetchall()
        if not rows:
            return None

        names_map = self.get_etf_names()
        etf_name = names_map.get((market, clean_code), "")
        for _, _, nm, _ in reversed(rows):
            if nm and nm.strip():
                etf_name = nm.strip()
                break

        full_series: list[dict[str, Any]] = []
        shares_yi_list: list[float] = []
        raw_pairs: list[tuple[str, float]] = []
        latest_nav: float | None = None
        latest_scale_yi: float | None = None

        for i, (td, shares, _, nav) in enumerate(rows):
            shares_yi = shares / 1e8
            shares_yi_list.append(shares_yi)
            raw_pairs.append((td, shares))

            diff_wan: float | None = None
            pct: float | None = None
            if i > 0:
                prev_s = rows[i - 1][1]
                diff_wan = round((shares - prev_s) / 10000.0, 2)
                if prev_s > 0:
                    pct = round(((shares - prev_s) / prev_s) * 100.0, 2)

            ma5_yi = (
                round(sum(shares_yi_list[max(0, i - 4) : i + 1]) / min(5, i + 1), 3)
            )
            ma20_yi = (
                round(sum(shares_yi_list[max(0, i - 19) : i + 1]) / min(20, i + 1), 3)
            )
            scale_yi = round(shares * nav / 1e8, 4) if (nav is not None and nav > 0) else None
            if nav is not None and nav > 0:
                latest_nav = round(nav, 4)
                latest_scale_yi = scale_yi

            full_series.append(
                {
                    "date": td,
                    "shares": shares,
                    "shares_yi": round(shares_yi, 3),
                    "diff_wan": diff_wan,
                    "pct": pct,
                    "ma5_yi": ma5_yi,
                    "ma20_yi": ma20_yi,
                    "nav": round(nav, 4) if nav is not None else None,
                    "scale_yi": scale_yi,
                }
            )

        def window_diff(n: int) -> tuple[float | None, float | None]:
            if len(rows) <= n:
                return None, None
            cur_s = rows[-1][1]
            prev_s = rows[-1 - n][1]
            dw = round((cur_s - prev_s) / 10000.0, 2)
            pc = round(((cur_s - prev_s) / prev_s) * 100.0, 2) if prev_s > 0 else None
            return dw, pc

        d1, p1 = window_diff(1)
        d5, p5 = window_diff(5)
        d20, p20 = window_diff(20)
        streak = _compute_streak(raw_pairs)

        recent_1y = shares_yi_list[-250:]
        high_1y = round(max(recent_1y), 3)
        low_1y = round(min(recent_1y), 3)
        cur_yi = shares_yi_list[-1]
        if high_1y > low_1y:
            pct_1y = round(((cur_yi - low_1y) / (high_1y - low_1y)) * 100.0, 1)
        else:
            pct_1y = 50.0

        limit_n = VALID_ETF_RANGES[range_key]
        sliced = full_series[-limit_n:] if limit_n else full_series

        return {
            "market": market,
            "market_label": "沪市" if market == "1" else "深市",
            "code": clean_code,
            "name": etf_name,
            "range": range_key,
            "total_points": len(full_series),
            "summary": {
                "latest_date": rows[-1][0],
                "first_date": rows[0][0],
                "latest_shares_yi": round(cur_yi, 3),
                "diff_1d_wan": d1,
                "pct_1d": p1,
                "diff_5d_wan": d5,
                "pct_5d": p5,
                "diff_20d_wan": d20,
                "pct_20d": p20,
                "streak": streak,
                "high_1y_yi": high_1y,
                "low_1y_yi": low_1y,
                "percentile_1y": pct_1y,
                "latest_nav": latest_nav,
                "latest_scale_yi": latest_scale_yi,
            },
            "series": sliced,
        }

    def get_market_trend(self, range_key: str = "1Y") -> dict[str, Any]:
        if range_key not in VALID_MARKET_RANGES:
            raise ValueError(f"无效 range 参数: {range_key}")

        self._ensure_fresh_cache()
        with self._lock:
            full_trend = self._market_trend_cache

        if full_trend is None:
            with self._connect() as conn:
                agg_rows = conn.execute(
                    """
                    SELECT trade_date, market, SUM(shares), COUNT(*)
                    FROM etf_shares NOT INDEXED
                    GROUP BY trade_date, market
                    ORDER BY trade_date
                    """
                ).fetchall()

            by_date: dict[str, dict[str, tuple[float, int]]] = {}
            for td, mkt, sum_s, cnt in agg_rows:
                by_date.setdefault(td, {})[mkt] = (sum_s, cnt)

            full_trend = []
            prev_sse: float | None = None
            prev_szse: float | None = None
            for td in sorted(by_date.keys()):
                day_map = by_date[td]
                sse_s, sse_cnt = day_map.get("1", (0.0, 0))
                szse_s, szse_cnt = day_map.get("0", (0.0, 0))

                sse_diff_yi = 0.0
                if sse_cnt > 0:
                    if prev_sse is not None:
                        sse_diff_yi = round((sse_s - prev_sse) / 1e8, 2)
                    prev_sse = sse_s

                szse_diff_yi = 0.0
                if szse_cnt > 0:
                    if prev_szse is not None:
                        szse_diff_yi = round((szse_s - prev_szse) / 1e8, 2)
                    prev_szse = szse_s

                sse_yi = round(sse_s / 1e8, 2)
                szse_yi = round(szse_s / 1e8, 2)
                full_trend.append(
                    {
                        "date": td,
                        "sse_yi": sse_yi,
                        "szse_yi": szse_yi,
                        "total_yi": round(sse_yi + szse_yi, 2),
                        "sse_diff_yi": sse_diff_yi,
                        "szse_diff_yi": szse_diff_yi,
                        "total_diff_yi": round(sse_diff_yi + szse_diff_yi, 2),
                        "sse_count": sse_cnt,
                        "szse_count": szse_cnt,
                        "total_count": sse_cnt + szse_cnt,
                    }
                )
            with self._lock:
                self._market_trend_cache = full_trend

        limit_n = VALID_MARKET_RANGES[range_key]
        sliced = full_trend[-limit_n:] if limit_n else full_trend
        return {
            "range": range_key,
            "total_days": len(full_trend),
            "series": sliced,
        }

    def get_status(self) -> dict[str, Any]:
        meta = self.get_meta()
        with self._connect() as conn:
            runs = [
                {
                    "id": r[0],
                    "run_at": r[1],
                    "mode": r[2],
                    "sse_date": r[3],
                    "sse_count": r[4],
                    "szse_date": r[5],
                    "szse_count": r[6],
                    "status": r[7],
                    "message": r[8],
                }
                for r in conn.execute(
                    """
                    SELECT id, run_at, mode, sse_date, sse_count, szse_date, szse_count, status, message
                    FROM sync_runs
                    ORDER BY id DESC
                    LIMIT 15
                    """
                ).fetchall()
            ]

        log_lines: list[str] = []
        if self.log_path.exists():
            all_lines = self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            log_lines = all_lines[-40:]

        return {
            "db_path": str(self.db_path),
            "meta": meta,
            "sync_runs": runs,
            "log_lines": log_lines,
        }


class SyncManager:
    """后台同步任务管理器（串联 etf_updater.run_daily）。"""

    def __init__(self, store: DashboardStore) -> None:
        self.store = store
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {
            "state": "idle",
            "started_at": None,
            "finished_at": None,
            "message": "尚未触发手动同步",
        }

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def start_sync(self, catchup: bool = True) -> tuple[bool, dict[str, Any]]:
        with self._lock:
            if self._state["state"] == "running":
                return False, dict(self._state)
            self._state = {
                "state": "running",
                "started_at": dt.datetime.now().isoformat(timespec="seconds"),
                "finished_at": None,
                "message": "正在从上交所与深交所拉取最新份额数据...",
            }

        def _worker() -> None:
            try:
                if not logging.getLogger("etf_updater").handlers:
                    eu.setup_logging(log_path=self.store.log_path)
                eu.run_daily(catchup=catchup, db_path=self.store.db_path)
                self.store.invalidate()
                meta = self.store.get_meta()
                msg = f"同步完成，当前最新交易日: {meta.get('latest_date')}"
                with self._lock:
                    self._state = {
                        "state": "ok",
                        "started_at": self._state["started_at"],
                        "finished_at": dt.datetime.now().isoformat(timespec="seconds"),
                        "message": msg,
                    }
            except Exception as exc:
                with self._lock:
                    self._state = {
                        "state": "error",
                        "started_at": self._state["started_at"],
                        "finished_at": dt.datetime.now().isoformat(timespec="seconds"),
                        "message": f"同步失败: {exc}",
                    }
            finally:
                self.store.invalidate()

        threading.Thread(target=_worker, name="etf-sync-worker", daemon=True).start()
        return True, self.get_state()


class DashboardHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        store: DashboardStore,
        sync_manager: SyncManager,
    ) -> None:
        self.store = store
        self.sync_manager = sync_manager
        super().__init__(server_address, handler_cls)


class DashboardHandler(BaseHTTPRequestHandler):
    """HTTP 路由处理器，静态资源严格白名单限制。"""

    server: DashboardHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        # 仅在 DEBUG 级别记录 HTTP 访问日志，避免控制台刷屏
        logging.getLogger("etf_dashboard").debug(format, *args)

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_static(self, file_path: Path, content_type: str) -> None:
        if not file_path.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Static asset not found"})
            return
        raw = file_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in STATIC_ROUTES:
            file_path, ctype = STATIC_ROUTES[path]
            self._send_static(file_path, ctype)
            return

        if path.startswith("/assets/"):
            resolved = _resolve_asset_file(path)
            if resolved is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Asset not found"})
                return
            self._send_static(*resolved)
            return

        qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)

        def param(key: str, default: str = "") -> str:
            vals = qs.get(key)
            return vals[0] if vals else default

        try:
            if path == "/api/meta":
                self._send_json(HTTPStatus.OK, self.server.store.get_meta())
                return

            if path == "/api/ranking":
                win_str = param("window", "1")
                limit_str = param("limit", "300")
                try:
                    window = int(win_str)
                    limit = int(limit_str)
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "window/limit 必须为整数"})
                    return
                res = self.server.store.query_ranking(
                    trade_date=param("date") or None,
                    window=window,
                    market=param("market", "all"),
                    preset=param("preset", "all"),
                    q=param("q", ""),
                    sort=param("sort", "diff_wan"),
                    order=param("order", "desc"),
                    limit=limit,
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/etf":
                market = param("market")
                code = param("code")
                range_key = param("range", "1Y").upper()
                res = self.server.store.get_etf_series(market, code, range_key)
                if res is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"未找到 ETF: {market}|{code}"})
                    return
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/market-trend":
                range_key = param("range", "1Y").upper()
                res = self.server.store.get_market_trend(range_key)
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/status":
                self._send_json(HTTPStatus.OK, self.server.store.get_status())
                return

            if path == "/api/sync/status":
                self._send_json(HTTPStatus.OK, self.server.sync_manager.get_state())
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"未知路径: {path}"})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            logging.getLogger("etf_dashboard").exception("处理请求出错 %s: %s", self.path, exc)
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/sync":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"未知路径: {parsed.path}"})
            return

        length = int(self.headers.get("Content-Length") or 0)
        catchup = True
        if length > 0:
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if isinstance(body, dict) and "catchup" in body:
                    catchup = bool(body["catchup"])
            except Exception:
                pass

        started, state = self.server.sync_manager.start_sync(catchup=catchup)
        status = HTTPStatus.ACCEPTED if started else HTTPStatus.CONFLICT
        self._send_json(status, state)


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    db_path: Path = DEFAULT_DB_PATH,
    log_path: Path = DEFAULT_LOG_PATH,
) -> DashboardHTTPServer:
    """创建并预热本地看板 HTTP 服务。"""
    store = DashboardStore(db_path=db_path, log_path=log_path)
    sync_manager = SyncManager(store=store)
    return DashboardHTTPServer((host, port), DashboardHandler, store, sync_manager)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="沪深 ETF 份额与资金流向本地 Web 看板")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite 数据库路径")
    parser.add_argument("--open", action="store_true", help="启动后自动用默认浏览器打开")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    args = build_parser().parse_args(argv)
    db_path = Path(args.db)
    server = create_server(host=args.host, port=args.port, db_path=db_path)

    # 预热元数据与全市场趋势缓存，确保首屏秒开
    try:
        server.store.get_meta()
        server.store.get_ranking_base(None, 1)
    except Exception as exc:
        logging.warning("启动预热失败（不影响服务监听）: %s", exc)

    url = f"http://{args.host}:{server.server_port}/"
    print(f"ETF 份额本地看板已启动: {url}")
    print("按 Ctrl+C 停止服务。")
    if args.open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭服务...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

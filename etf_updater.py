"""每日自动获取沪深交易所 ETF 份额并写入本地 SQLite 数据库与每日汇总报表。

仅使用 Python 3.13 标准库，无任何第三方依赖。
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import datetime as dt
import io
import json
import logging
import os
import random
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Iterable

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "etf_shares.db"
OUTPUT_DAILY_DIR = BASE_DIR / "output" / "daily"
LOG_DIR = BASE_DIR / "logs"
LOG_PATH = LOG_DIR / "etf_updater.log"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

SSE_QUERY_URL = "https://query.sse.com.cn/commonQuery.do"
SSE_SQL_ID = "COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L"
SSE_REFERER = "https://www.sse.com.cn/"

SZSE_JSON_URL = "https://fund.szse.cn/api/report/ShowReport/data"
SZSE_REPORT_URL = "https://fund.szse.cn/api/report/ShowReport"
SZSE_REFERER = "https://fund.szse.cn/marketdata/fundslist/index.html"

SZSE_DATE_RE = re.compile(r"[（(](\d{4}-\d{2}-\d{2})[）)]")
CELL_REF_RE = re.compile(r"^([A-Za-z]+)")
SPREADSHEET_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def setup_logging(verbose: bool = False, log_path: Path = LOG_PATH) -> logging.Logger:
    """初始化控制台与文件日志。"""
    resolved_log = Path(log_path)
    resolved_log.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("etf_updater")
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

    file_handler = logging.FileHandler(resolved_log, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
    stream_handler.setFormatter(fmt)
    logger.addHandler(stream_handler)
    return logger


def _connect_db(db_path: Path) -> contextlib.AbstractContextManager[sqlite3.Connection]:
    """打开并确保在退出上下文时关闭 SQLite 连接。"""
    target = Path(db_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    return contextlib.closing(sqlite3.connect(target, timeout=15))


def normalize_date_str(date_str: str) -> tuple[str, str]:
    """将 YYYYMMDD 或 YYYY-MM-DD 转为 (YYYYMMDD, YYYY-MM-DD)。"""
    cleaned = date_str.strip().replace("-", "")
    if len(cleaned) != 8 or not cleaned.isdigit():
        raise ValueError(f"无效日期格式: {date_str!r}，期望 YYYYMMDD 或 YYYY-MM-DD")
    dt.datetime.strptime(cleaned, "%Y%m%d")
    return cleaned, f"{cleaned[:4]}-{cleaned[4:6]}-{cleaned[6:8]}"


def is_szse_etf_code(code: str, known_etf_codes: set[str] | None = None) -> bool:
    """判断深交所代码是否为 ETF（排除 LOF 16xxxx 与 REITs 18xxxx）。"""
    c = code.strip()
    if known_etf_codes and c in known_etf_codes:
        return True
    return len(c) == 6 and c.startswith(("158", "159"))


def http_get_bytes(
    url: str,
    headers: dict[str, str],
    timeout: int = 20,
    retries: int = 3,
    backoff: float = 2.0,
) -> bytes:
    """带指数退避重试的 HTTP GET 请求。"""
    logger = logging.getLogger("etf_updater")
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt < retries:
                delay = backoff * (2 ** (attempt - 1))
                logger.warning(
                    "请求失败 (%s/%s): %s -> %s，%.1fs 后重试",
                    attempt,
                    retries,
                    url,
                    exc,
                    delay,
                )
                time.sleep(delay)
    raise RuntimeError(f"请求多次失败: {url} -> {last_exc}") from last_exc


def _col_letters_to_index(letters: str) -> int:
    """将 Excel 列字母（A..ZZ）转换为从 0 开始的列索引。"""
    idx = 0
    for ch in letters.upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def parse_xlsx_rows(raw_bytes: bytes) -> list[list[str]]:
    """纯标准库解析 .xlsx 首个工作表，按单元格坐标对齐列。"""
    ns = {"s": SPREADSHEET_NS}
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        names = set(zf.namelist())
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall("s:si", ns):
                shared_strings.append(
                    "".join(t.text or "" for t in si.findall(".//s:t", ns))
                )

        sheet_path = "xl/worksheets/sheet1.xml"
        if sheet_path not in names:
            candidates = sorted(
                n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
            )
            if not candidates:
                raise ValueError("xlsx 文件中未找到工作表 XML")
            sheet_path = candidates[0]

        sheet_root = ET.fromstring(zf.read(sheet_path))
        rows: list[list[str]] = []
        for row_el in sheet_root.findall(".//s:sheetData/s:row", ns):
            row_map: dict[int, str] = {}
            next_col = 0
            for cell_el in row_el.findall("s:c", ns):
                ref = cell_el.attrib.get("r", "")
                match = CELL_REF_RE.match(ref)
                col_idx = _col_letters_to_index(match.group(1)) if match else next_col
                next_col = col_idx + 1

                cell_type = cell_el.attrib.get("t", "")
                if cell_type == "s":
                    v_el = cell_el.find("s:v", ns)
                    val = (
                        shared_strings[int(v_el.text)]
                        if v_el is not None and v_el.text is not None
                        else ""
                    )
                elif cell_type == "inlineStr":
                    is_el = cell_el.find("s:is", ns)
                    val = (
                        "".join(t.text or "" for t in is_el.findall(".//s:t", ns))
                        if is_el is not None
                        else ""
                    )
                else:
                    v_el = cell_el.find("s:v", ns)
                    if v_el is not None and v_el.text is not None:
                        val = v_el.text
                    else:
                        is_el = cell_el.find("s:is", ns)
                        val = (
                            "".join(t.text or "" for t in is_el.findall(".//s:t", ns))
                            if is_el is not None
                            else ""
                        )
                row_map[col_idx] = val.strip()

            if row_map:
                width = max(row_map.keys()) + 1
                rows.append([row_map.get(i, "") for i in range(width)])
            else:
                rows.append([])
        return rows


def detect_share_unit_multiplier(header_text: str) -> float:
    """从深交所表头动态识别份额单位，返回换算到“份”的乘数。"""
    text = header_text.replace("（", "(").replace("）", ")")
    if "(万份)" in text:
        return 10000.0
    if "(份)" in text:
        return 1.0
    raise ValueError(f"无法识别份额列单位: {header_text!r}")


def parse_sse_payload(payload: dict) -> tuple[str | None, list[dict]]:
    """解析上交所 ETF 规模 JSON 响应（TOT_VOL 单位为万份）。"""
    rows = payload.get("result")
    if not rows:
        page_help = payload.get("pageHelp") or {}
        rows = page_help.get("data") or []
    if not rows:
        return None, []

    resolved_date: str | None = None
    records: list[dict] = []
    for item in rows:
        raw_date = str(item.get("STAT_DATE") or "").strip()
        code = str(item.get("SEC_CODE") or "").strip()
        raw_vol = str(item.get("TOT_VOL") or "").strip().replace(",", "")
        if not raw_date or not code or not raw_vol or raw_vol == "-":
            continue
        trade_date, _ = normalize_date_str(raw_date)
        if resolved_date is None:
            resolved_date = trade_date
        shares = round(float(raw_vol) * 10000.0, 3)
        records.append(
            {
                "market": "1",
                "code": code,
                "trade_date": trade_date,
                "shares": shares,
                "name": str(item.get("SEC_NAME") or "").strip() or None,
                "nav": None,
                "source": "sse_api",
            }
        )
    return resolved_date, records


def fetch_sse_day(trade_date: str | None = None) -> tuple[str | None, list[dict]]:
    """从上交所获取指定日期（或最新交易日）的 ETF 份额数据。"""
    params: dict[str, str] = {
        "isPagination": "false",
        "sqlId": SSE_SQL_ID,
    }
    if trade_date:
        _, dashed = normalize_date_str(trade_date)
        params["STAT_DATE"] = dashed

    url = f"{SSE_QUERY_URL}?{urllib.parse.urlencode(params)}"
    headers = {
        "Referer": SSE_REFERER,
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/javascript, */*; q=0.01",
    }
    raw = http_get_bytes(url, headers=headers)
    payload = json.loads(raw.decode("utf-8"))
    return parse_sse_payload(payload)


def extract_szse_latest_meta(resp_json: list[dict]) -> tuple[str, int]:
    """从深交所 1000_lf 元数据中提取官方披露日期与记录总数（不使用 subname）。"""
    if not resp_json or not isinstance(resp_json, list):
        raise ValueError("深交所 1000_lf JSON 结构异常")
    meta = resp_json[0].get("metadata") or {}
    cols = meta.get("cols") or {}
    dqgm_header = str(cols.get("dqgm") or "")
    match = SZSE_DATE_RE.search(dqgm_header)
    if not match:
        raise ValueError(f"未能从 dqgm 列头解析披露日期: {dqgm_header!r}")
    trade_date, _ = normalize_date_str(match.group(1))
    record_count = int(meta.get("recordcount") or 0)
    return trade_date, record_count


def parse_szse_latest_xlsx(raw_bytes: bytes, trade_date: str) -> list[dict]:
    """解析深交所 1000_lf 导出的 .xlsx，精确到单份并提取单位净值。"""
    rows = parse_xlsx_rows(raw_bytes)
    if len(rows) < 2:
        raise ValueError("深交所 xlsx 数据为空")

    headers = rows[0]
    col_code = next((i for i, h in enumerate(headers) if "基金代码" in h), None)
    col_name = next((i for i, h in enumerate(headers) if "基金简称" in h), None)
    col_type = next((i for i, h in enumerate(headers) if "基金类别" in h), None)
    col_share = next((i for i, h in enumerate(headers) if "当前规模" in h), None)
    col_nav = next((i for i, h in enumerate(headers) if "净值" in h), None)
    if col_code is None or col_share is None:
        raise ValueError(f"深交所 xlsx 缺少必要列: {headers!r}")

    multiplier = detect_share_unit_multiplier(headers[col_share])
    source = "szse_xlsx" if multiplier == 1.0 else "szse_jjgm"

    records: list[dict] = []
    for row in rows[1:]:
        if len(row) <= max(col_code, col_share):
            continue
        code = row[col_code].strip()
        raw_share = row[col_share].strip().replace(",", "")
        if not code or not raw_share or raw_share == "-":
            continue
        if col_type is not None and len(row) > col_type:
            fund_type = row[col_type].strip()
            if fund_type and fund_type != "ETF":
                continue
        shares = round(float(raw_share) * multiplier, 3)
        name = (
            row[col_name].strip()
            if col_name is not None and len(row) > col_name
            else ""
        )
        nav: float | None = None
        if col_nav is not None and len(row) > col_nav:
            raw_nav = row[col_nav].strip().replace(",", "")
            if raw_nav and raw_nav != "-":
                try:
                    nav = float(raw_nav)
                except ValueError:
                    nav = None
        records.append(
            {
                "market": "0",
                "code": code,
                "trade_date": trade_date,
                "shares": shares,
                "name": name or None,
                "nav": nav,
                "source": source,
            }
        )
    return records


def fetch_szse_latest() -> tuple[str, list[dict]]:
    """从深交所获取最新披露交易日的全市场 ETF 份额与净值。"""
    logger = logging.getLogger("etf_updater")
    headers = {
        "Referer": SZSE_REFERER,
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/javascript, */*; q=0.01",
    }
    meta_params = urllib.parse.urlencode(
        {
            "SHOWTYPE": "JSON",
            "CATALOGID": "1000_lf",
            "TABKEY": "tab1",
            "selectJjlb": "ETF",
            "PAGENO": "1",
            "random": f"{random.random():.16f}",
        }
    )
    meta_raw = http_get_bytes(f"{SZSE_JSON_URL}?{meta_params}", headers=headers)
    trade_date, expected_count = extract_szse_latest_meta(
        json.loads(meta_raw.decode("utf-8"))
    )

    xlsx_params = urllib.parse.urlencode(
        {
            "SHOWTYPE": "xlsx",
            "CATALOGID": "1000_lf",
            "TABKEY": "tab1",
            "selectJjlb": "ETF",
            "random": f"{random.random():.16f}",
        }
    )
    xlsx_headers = {
        "Referer": SZSE_REFERER,
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
    }
    xlsx_raw = http_get_bytes(f"{SZSE_REPORT_URL}?{xlsx_params}", headers=xlsx_headers)
    records = parse_szse_latest_xlsx(xlsx_raw, trade_date)
    if not records:
        raise ValueError("深交所 xlsx 解析得到 0 条 ETF 记录")

    if expected_count > 0:
        diff_ratio = abs(len(records) - expected_count) / expected_count
        if diff_ratio > 0.05:
            logger.warning(
                "深交所条数校验差异超过 5%%: xlsx=%d, metadata.recordcount=%d",
                len(records),
                expected_count,
            )
    return trade_date, records


def parse_szse_jjgm_xlsx(
    raw_bytes: bytes, known_etf_codes: set[str] | None = None
) -> list[dict]:
    """解析深交所 fund_jjgm 历史规模 xlsx，仅保留深市 ETF。"""
    rows = parse_xlsx_rows(raw_bytes)
    if len(rows) < 2:
        return []
    headers = rows[0]
    col_date = next((i for i, h in enumerate(headers) if "日期" in h), None)
    col_code = next((i for i, h in enumerate(headers) if "基金代码" in h), None)
    col_name = next((i for i, h in enumerate(headers) if "基金简称" in h), None)
    col_share = next((i for i, h in enumerate(headers) if "基金规模" in h), None)
    if col_date is None or col_code is None or col_share is None:
        raise ValueError(f"fund_jjgm xlsx 缺少必要列: {headers!r}")

    multiplier = detect_share_unit_multiplier(headers[col_share])
    source = "szse_xlsx" if multiplier == 1.0 else "szse_jjgm"

    records: list[dict] = []
    for row in rows[1:]:
        if len(row) <= max(col_date, col_code, col_share):
            continue
        code = row[col_code].strip()
        if not is_szse_etf_code(code, known_etf_codes):
            continue
        raw_date = row[col_date].strip()
        raw_share = row[col_share].strip().replace(",", "")
        if not raw_date or not raw_share or raw_share == "-":
            continue
        trade_date, _ = normalize_date_str(raw_date)
        shares = round(float(raw_share) * multiplier, 3)
        name = (
            row[col_name].strip()
            if col_name is not None and len(row) > col_name
            else ""
        )
        records.append(
            {
                "market": "0",
                "code": code,
                "trade_date": trade_date,
                "shares": shares,
                "name": name or None,
                "nav": None,
                "source": source,
            }
        )
    return records


def parse_szse_jjgm_json_rows(
    data_rows: list[dict], known_etf_codes: set[str] | None = None
) -> list[dict]:
    """解析深交所 fund_jjgm 分页 JSON 数据行（current_size 单位为万份）。"""
    records: list[dict] = []
    for item in data_rows:
        code = str(item.get("fund_code") or "").strip()
        if not is_szse_etf_code(code, known_etf_codes):
            continue
        raw_date = str(item.get("size_date") or "").strip()
        raw_val = str(item.get("current_size") or "").strip().replace(",", "")
        if not raw_date or not raw_val or raw_val == "-":
            continue
        trade_date, _ = normalize_date_str(raw_date)
        shares = round(float(raw_val) * 10000.0, 3)
        records.append(
            {
                "market": "0",
                "code": code,
                "trade_date": trade_date,
                "shares": shares,
                "name": str(item.get("security_short_name") or "").strip() or None,
                "nav": None,
                "source": "szse_jjgm",
            }
        )
    return records


def fetch_szse_history_range(
    start_date: str,
    end_date: str,
    known_etf_codes: set[str] | None = None,
) -> list[dict]:
    """按日期区间拉取深交所历史 ETF 份额，优先尝试单次 xlsx 导出，失败时回退分页 JSON。"""
    logger = logging.getLogger("etf_updater")
    _, start_dashed = normalize_date_str(start_date)
    _, end_dashed = normalize_date_str(end_date)

    xlsx_headers = {
        "Referer": SZSE_REFERER,
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
    }
    xlsx_params = urllib.parse.urlencode(
        {
            "SHOWTYPE": "xlsx",
            "CATALOGID": "fund_jjgm",
            "TABKEY": "tab1",
            "txtStart": start_dashed,
            "txtEnd": end_dashed,
            "random": f"{random.random():.16f}",
        }
    )
    try:
        raw_xlsx = http_get_bytes(
            f"{SZSE_REPORT_URL}?{xlsx_params}", headers=xlsx_headers, timeout=45
        )
        if raw_xlsx[:4] == b"PK\x03\x04":
            parsed = parse_szse_jjgm_xlsx(raw_xlsx, known_etf_codes=known_etf_codes)
            logger.info(
                "深交所历史回溯 [%s ~ %s] 使用 fund_jjgm xlsx 获取 %d 条 ETF 记录",
                start_dashed,
                end_dashed,
                len(parsed),
            )
            return parsed
    except Exception as exc:
        logger.debug("fund_jjgm xlsx 不可用，回退分页 JSON: %s", exc)

    json_headers = {
        "Referer": SZSE_REFERER,
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/javascript, */*; q=0.01",
    }
    all_records: list[dict] = []
    page = 1
    page_count = 1
    while page <= page_count:
        params = urllib.parse.urlencode(
            {
                "SHOWTYPE": "JSON",
                "CATALOGID": "fund_jjgm",
                "TABKEY": "tab1",
                "txtStart": start_dashed,
                "txtEnd": end_dashed,
                "PAGENO": str(page),
                "random": f"{random.random():.16f}",
            }
        )
        raw = http_get_bytes(f"{SZSE_JSON_URL}?{params}", headers=json_headers)
        payload = json.loads(raw.decode("utf-8"))
        if not payload or not isinstance(payload, list):
            break
        meta = payload[0].get("metadata") or {}
        page_count = int(meta.get("pagecount") or 0)
        data_rows = payload[0].get("data") or []
        all_records.extend(
            parse_szse_jjgm_json_rows(data_rows, known_etf_codes=known_etf_codes)
        )
        if page == 1:
            logger.info(
                "深交所历史回溯 [%s ~ %s] 分页 JSON 共 %d 页 (%s 条全基金记录)",
                start_dashed,
                end_dashed,
                page_count,
                meta.get("recordcount"),
            )
        page += 1
        if page <= page_count:
            time.sleep(0.2)
    return all_records


def init_db(conn: sqlite3.Connection) -> None:
    """初始化 SQLite 表结构。"""
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS etf_shares (
            market TEXT NOT NULL,
            code TEXT NOT NULL,
            trade_date TEXT NOT NULL,
            shares REAL NOT NULL,
            name TEXT,
            nav REAL,
            source TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (market, code, trade_date)
        );
        CREATE INDEX IF NOT EXISTS idx_etf_shares_date
            ON etf_shares (trade_date);
        CREATE TABLE IF NOT EXISTS sync_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_at TEXT NOT NULL,
            mode TEXT NOT NULL,
            sse_date TEXT,
            sse_count INTEGER DEFAULT 0,
            szse_date TEXT,
            szse_count INTEGER DEFAULT 0,
            status TEXT NOT NULL,
            message TEXT
        );
        """
    )
    conn.commit()


def upsert_records(
    conn: sqlite3.Connection, records: Iterable[dict], force: bool = False
) -> int:
    """幂等写入记录；默认保护高精度 szse_xlsx 不被低精度 szse_jjgm 覆盖。"""
    now = dt.datetime.now().isoformat(timespec="seconds")
    rows = [
        (
            r["market"],
            r["code"],
            r["trade_date"],
            float(r["shares"]),
            r.get("name"),
            r.get("nav"),
            r["source"],
            now,
        )
        for r in records
    ]
    if not rows:
        return 0

    if force:
        sql = """
        INSERT INTO etf_shares (market, code, trade_date, shares, name, nav, source, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(market, code, trade_date) DO UPDATE SET
            shares = excluded.shares,
            name = COALESCE(NULLIF(excluded.name, ''), etf_shares.name),
            nav = COALESCE(excluded.nav, etf_shares.nav),
            source = excluded.source,
            updated_at = excluded.updated_at
        """
    else:
        sql = """
        INSERT INTO etf_shares (market, code, trade_date, shares, name, nav, source, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(market, code, trade_date) DO UPDATE SET
            shares = CASE
                WHEN etf_shares.source = 'szse_xlsx' AND excluded.source = 'szse_jjgm'
                THEN etf_shares.shares
                ELSE excluded.shares
            END,
            name = COALESCE(NULLIF(excluded.name, ''), etf_shares.name),
            nav = COALESCE(excluded.nav, etf_shares.nav),
            source = CASE
                WHEN etf_shares.source = 'szse_xlsx' AND excluded.source = 'szse_jjgm'
                THEN etf_shares.source
                ELSE excluded.source
            END,
            updated_at = excluded.updated_at
        """
    conn.executemany(sql, rows)
    conn.commit()
    return len(rows)


def get_latest_dates(conn: sqlite3.Connection) -> dict[str, str | None]:
    """查询沪深两市各自在库中的最新交易日期。"""
    out: dict[str, str | None] = {"0": None, "1": None}
    for mkt, max_dt in conn.execute(
        "SELECT market, MAX(trade_date) FROM etf_shares GROUP BY market"
    ):
        if mkt in out:
            out[mkt] = max_dt
    return out


def get_known_szse_codes(conn: sqlite3.Connection) -> set[str]:
    """从数据库中读取已知的深交所 ETF 代码集合。"""
    rows = conn.execute(
        "SELECT DISTINCT code FROM etf_shares WHERE market = '0'"
    ).fetchall()
    return {r[0] for r in rows}


def query_daily_summary_rows(conn: sqlite3.Connection, trade_date: str) -> list[dict]:
    """查询指定交易日的 ETF 份额变动明细（与上一交易日对比）。"""
    yyyymmdd, _ = normalize_date_str(trade_date)
    rows = conn.execute(
        """
        SELECT
            cur.trade_date,
            cur.market,
            cur.code,
            COALESCE(
                NULLIF(cur.name, ''),
                (
                    SELECT n.name
                    FROM etf_shares n
                    WHERE n.market = cur.market
                      AND n.code = cur.code
                      AND n.name IS NOT NULL
                      AND n.name != ''
                    ORDER BY n.trade_date DESC
                    LIMIT 1
                ),
                ''
            ) AS etf_name,
            cur.shares AS cur_shares,
            (
                SELECT p.shares
                FROM etf_shares p
                WHERE p.market = cur.market
                  AND p.code = cur.code
                  AND p.trade_date < cur.trade_date
                ORDER BY p.trade_date DESC
                LIMIT 1
            ) AS prev_shares,
            cur.nav
        FROM etf_shares cur
        WHERE cur.trade_date = ?
        """,
        (yyyymmdd,),
    ).fetchall()

    result: list[dict] = []
    for td, market, code, name, cur_shares, prev_shares, nav in rows:
        diff_wan: float | None = None
        pct_change: float | None = None
        if prev_shares is not None:
            diff_shares = cur_shares - prev_shares
            diff_wan = diff_shares / 10000.0
            if prev_shares > 0:
                pct_change = (diff_shares / prev_shares) * 100.0
        scale_yi = (cur_shares * nav / 1e8) if (nav is not None and nav > 0) else None
        result.append(
            {
                "trade_date": td,
                "market": market,
                "market_label": "沪市" if market == "1" else "深市",
                "code": code,
                "name": name or "",
                "cur_shares": cur_shares,
                "cur_wan": cur_shares / 10000.0,
                "prev_shares": prev_shares,
                "diff_wan": diff_wan,
                "pct_change": pct_change,
                "nav": nav,
                "scale_yi": scale_yi,
            }
        )

    result.sort(
        key=lambda r: (
            0 if r["diff_wan"] is not None else 1,
            -(r["diff_wan"] if r["diff_wan"] is not None else 0.0),
            r["market"],
            r["code"],
        )
    )
    return result


def export_daily_summary_csv(
    conn: sqlite3.Connection,
    trade_date: str,
    output_daily_dir: Path = OUTPUT_DAILY_DIR,
) -> Path:
    """导出 Excel 可直接打开的每日份额变动汇总表（UTF-8 BOM）。"""
    yyyymmdd, _ = normalize_date_str(trade_date)
    summary_rows = query_daily_summary_rows(conn, yyyymmdd)
    out_path = output_daily_dir / f"etf_summary_{yyyymmdd}.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_name(out_path.name + ".tmp")

    headers = [
        "交易日期",
        "市场",
        "ETF代码",
        "ETF简称",
        "当日份额(份)",
        "当日份额(万份)",
        "前日份额(份)",
        "份额变动(万份)",
        "份额变动率(%)",
        "单位净值",
        "估算规模(亿元)",
    ]
    with tmp_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        for r in summary_rows:
            writer.writerow(
                [
                    r["trade_date"],
                    r["market_label"],
                    r["code"],
                    r["name"],
                    f"{r['cur_shares']:.3f}",
                    f"{r['cur_wan']:.2f}",
                    f"{r['prev_shares']:.3f}" if r["prev_shares"] is not None else "",
                    f"{r['diff_wan']:.2f}" if r["diff_wan"] is not None else "",
                    f"{r['pct_change']:.2f}" if r["pct_change"] is not None else "",
                    f"{r['nav']:.4f}" if r["nav"] is not None else "",
                    f"{r['scale_yi']:.4f}" if r["scale_yi"] is not None else "",
                ]
            )
    os.replace(tmp_path, out_path)
    return out_path


def _iter_weekdays(start_yyyymmdd: str, end_yyyymmdd: str) -> list[str]:
    """生成闭区间 [start, end] 内的所有工作日 YYYYMMDD。"""
    start_d = dt.datetime.strptime(start_yyyymmdd, "%Y%m%d").date()
    end_d = dt.datetime.strptime(end_yyyymmdd, "%Y%m%d").date()
    days: list[str] = []
    cur = start_d
    while cur <= end_d:
        if cur.weekday() < 5:
            days.append(cur.strftime("%Y%m%d"))
        cur += dt.timedelta(days=1)
    return days


def _log_sync_run(
    conn: sqlite3.Connection,
    mode: str,
    sse_date: str | None,
    sse_count: int,
    szse_date: str | None,
    szse_count: int,
    status: str,
    message: str,
) -> None:
    conn.execute(
        """
        INSERT INTO sync_runs (run_at, mode, sse_date, sse_count, szse_date, szse_count, status, message)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            dt.datetime.now().isoformat(timespec="seconds"),
            mode,
            sse_date,
            sse_count,
            szse_date,
            szse_count,
            status,
            message,
        ),
    )
    conn.commit()


def _log_top_movers(conn: sqlite3.Connection, trade_date: str) -> None:
    logger = logging.getLogger("etf_updater")
    rows = [r for r in query_daily_summary_rows(conn, trade_date) if r["diff_wan"] is not None]
    if not rows:
        return
    top_in = rows[:5]
    top_out = sorted(rows, key=lambda r: r["diff_wan"])[:5]
    logger.info(
        "=== %s 净申购前 5（万份）: %s ===",
        trade_date,
        "; ".join(f"{r['code']}({r['name']}) {r['diff_wan']:+.2f}" for r in top_in),
    )
    logger.info(
        "=== %s 净赎回前 5（万份）: %s ===",
        trade_date,
        "; ".join(f"{r['code']}({r['name']}) {r['diff_wan']:+.2f}" for r in top_out),
    )


def run_daily(
    catchup: bool = False,
    db_path: Path = DB_PATH,
    output_daily_dir: Path = OUTPUT_DAILY_DIR,
) -> None:
    """执行每日同步：拉取最新沪深份额，可选自动补漏，写入 SQLite 并导出汇总报表。"""
    logger = logging.getLogger("etf_updater")
    with _connect_db(db_path) as conn:
        init_db(conn)
        prev_dates = get_latest_dates(conn)

        errors: list[str] = []
        sse_date: str | None = None
        sse_records: list[dict] = []
        szse_date: str | None = None
        szse_records: list[dict] = []

        try:
            sse_date, sse_records = fetch_sse_day(None)
        except Exception as exc:
            logger.exception("上交所最新数据获取失败: %s", exc)
            errors.append(f"上交所失败: {exc}")

        try:
            szse_date, szse_records = fetch_szse_latest()
        except Exception as exc:
            logger.exception("深交所最新数据获取失败: %s", exc)
            errors.append(f"深交所失败: {exc}")

        affected_dates: set[str] = set()
        if sse_date and sse_records:
            upsert_records(conn, sse_records)
            affected_dates.add(sse_date)
            logger.info("上交所最新数据 %s: %d 条", sse_date, len(sse_records))
        if szse_date and szse_records:
            upsert_records(conn, szse_records)
            affected_dates.add(szse_date)
            logger.info("深交所最新数据 %s: %d 条", szse_date, len(szse_records))

        if catchup:
            if prev_dates["1"] and sse_date and prev_dates["1"] < sse_date:
                try:
                    start_d = (
                        dt.datetime.strptime(prev_dates["1"], "%Y%m%d").date()
                        + dt.timedelta(days=1)
                    ).strftime("%Y%m%d")
                    end_d = (
                        dt.datetime.strptime(sse_date, "%Y%m%d").date()
                        - dt.timedelta(days=1)
                    ).strftime("%Y%m%d")
                    for day in _iter_weekdays(start_d, end_d):
                        d_res, d_recs = fetch_sse_day(day)
                        if d_res and d_recs:
                            upsert_records(conn, d_recs)
                            affected_dates.add(d_res)
                            logger.info("上交所补齐 %s: %d 条", d_res, len(d_recs))
                        time.sleep(0.2)
                except Exception as exc:
                    logger.exception("上交所历史补齐失败: %s", exc)
                    errors.append(f"上交所补齐失败: {exc}")

            if prev_dates["0"] and szse_date and prev_dates["0"] < szse_date:
                try:
                    start_d = (
                        dt.datetime.strptime(prev_dates["0"], "%Y%m%d").date()
                        + dt.timedelta(days=1)
                    ).strftime("%Y%m%d")
                    end_d = (
                        dt.datetime.strptime(szse_date, "%Y%m%d").date()
                        - dt.timedelta(days=1)
                    ).strftime("%Y%m%d")
                    if start_d <= end_d:
                        known_codes = get_known_szse_codes(conn) | {r["code"] for r in szse_records}
                        hist_recs = fetch_szse_history_range(
                            start_d, end_d, known_etf_codes=known_codes
                        )
                        if hist_recs:
                            upsert_records(conn, hist_recs)
                            for r in hist_recs:
                                affected_dates.add(r["trade_date"])
                            logger.info("深交所补齐 [%s~%s]: %d 条", start_d, end_d, len(hist_recs))
                except Exception as exc:
                    logger.exception("深交所历史补齐失败: %s", exc)
                    errors.append(f"深交所补齐失败: {exc}")

        for td in sorted(affected_dates):
            daily_csv = export_daily_summary_csv(conn, td, output_daily_dir=output_daily_dir)
            logger.info("已生成每日汇总: %s", daily_csv.name)

        focus_date = szse_date or sse_date
        if focus_date and focus_date in affected_dates:
            _log_top_movers(conn, focus_date)

        if not errors:
            status = "ok"
        elif affected_dates:
            status = "partial"
        else:
            status = "error"

        msg = f"dates={sorted(affected_dates)}"
        if errors:
            msg = f"{msg}; errors={'; '.join(errors)}"

        _log_sync_run(
            conn,
            mode="daily+catchup" if catchup else "daily",
            sse_date=sse_date,
            sse_count=len(sse_records),
            szse_date=szse_date,
            szse_count=len(szse_records),
            status=status,
            message=msg,
        )
        if errors:
            raise RuntimeError("; ".join(errors))


def run_backfill(
    start_date: str,
    end_date: str,
    market: str = "all",
    db_path: Path = DB_PATH,
    output_daily_dir: Path = OUTPUT_DAILY_DIR,
) -> None:
    """按日期区间从交易所回溯历史 ETF 份额数据。"""
    logger = logging.getLogger("etf_updater")
    start_ymd, _ = normalize_date_str(start_date)
    end_ymd, _ = normalize_date_str(end_date)
    if start_ymd > end_ymd:
        raise ValueError("起始日期不能晚于结束日期")

    with _connect_db(db_path) as conn:
        init_db(conn)

        affected_dates: set[str] = set()
        sse_count = 0
        szse_count = 0

        if market in ("all", "sse"):
            for day in _iter_weekdays(start_ymd, end_ymd):
                d_res, d_recs = fetch_sse_day(day)
                if d_res and d_recs:
                    upsert_records(conn, d_recs)
                    affected_dates.add(d_res)
                    sse_count += len(d_recs)
                    logger.info("上交所回溯 %s: %d 条", d_res, len(d_recs))
                time.sleep(0.2)

        if market in ("all", "szse"):
            known_codes = get_known_szse_codes(conn)
            try:
                _, latest_szse_recs = fetch_szse_latest()
                known_codes |= {r["code"] for r in latest_szse_recs}
            except Exception as exc:
                logger.warning("刷新深交所最新 ETF 列表失败，沿用库内代码表: %s", exc)

            hist_recs = fetch_szse_history_range(
                start_ymd, end_ymd, known_etf_codes=known_codes
            )
            if hist_recs:
                upsert_records(conn, hist_recs)
                szse_count = len(hist_recs)
                for r in hist_recs:
                    affected_dates.add(r["trade_date"])
                logger.info("深交所回溯 [%s~%s]: %d 条", start_ymd, end_ymd, szse_count)

        for td in sorted(affected_dates):
            export_daily_summary_csv(conn, td, output_daily_dir=output_daily_dir)

        _log_sync_run(
            conn,
            mode=f"backfill:{market}",
            sse_date=end_ymd if sse_count else None,
            sse_count=sse_count,
            szse_date=end_ymd if szse_count else None,
            szse_count=szse_count,
            status="ok",
            message=f"range={start_ymd}~{end_ymd}, dates={len(affected_dates)}",
        )


def run_export(
    trade_date: str | None = None,
    db_path: Path = DB_PATH,
    output_daily_dir: Path = OUTPUT_DAILY_DIR,
) -> None:
    """仅根据本地数据库导出每日汇总 CSV（不联网）。"""
    logger = logging.getLogger("etf_updater")
    with _connect_db(db_path) as conn:
        init_db(conn)
        target_date = trade_date
        if not target_date:
            row = conn.execute("SELECT MAX(trade_date) FROM etf_shares").fetchone()
            target_date = row[0] if row and row[0] else None
        if target_date:
            daily_csv = export_daily_summary_csv(conn, target_date, output_daily_dir=output_daily_dir)
            logger.info("已导出 %s: %s", target_date, daily_csv)


def run_status(db_path: Path = DB_PATH) -> None:
    """输出当前数据库统计、两市最新日期与近期同步记录。"""
    target_db = Path(db_path)
    if not target_db.exists():
        print(f"数据库尚未初始化: {target_db}")
        return
    with _connect_db(target_db) as conn:
        total, codes = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT market || '|' || code) FROM etf_shares"
        ).fetchone()
        print(f"数据库路径: {target_db}")
        print(f"总记录数: {total:,} | 唯一 ETF 数量: {codes:,}")
        for mkt, cnt, uniq, min_d, max_d in conn.execute(
            """
            SELECT market, COUNT(*), COUNT(DISTINCT code), MIN(trade_date), MAX(trade_date)
            FROM etf_shares
            GROUP BY market
            ORDER BY market
            """
        ):
            label = "深市(0)" if mkt == "0" else "沪市(1)"
            print(f"  {label}: {cnt:,} 条 | {uniq:,} 只 | 日期范围 {min_d} ~ {max_d}")
        runs = conn.execute(
            """
            SELECT run_at, mode, sse_date, sse_count, szse_date, szse_count, status
            FROM sync_runs
            ORDER BY id DESC
            LIMIT 5
            """
        ).fetchall()
        if runs:
            print("最近同步记录:")
            for r in runs:
                print(
                    f"  [{r[0]}] {r[1]} | 沪 {r[2]}({r[3]}) | 深 {r[4]}({r[5]}) | {r[6]}"
                )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="沪深交易所 ETF 每日份额自动获取与本地看板数据工具"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="输出调试日志")
    sub = parser.add_subparsers(dest="command", required=True)

    p_daily = sub.add_parser("daily", help="获取交易所最新数据并更新本地库与汇总 CSV")
    p_daily.add_argument(
        "--catchup", action="store_true", help="自动补齐库内最新日期与交易所最新日期之间的缺口"
    )

    p_backfill = sub.add_parser("backfill", help="按起止日期回溯历史份额数据")
    p_backfill.add_argument("--start", required=True, help="开始日期 YYYYMMDD 或 YYYY-MM-DD")
    p_backfill.add_argument("--end", required=True, help="结束日期 YYYYMMDD 或 YYYY-MM-DD")
    p_backfill.add_argument(
        "--market", choices=["all", "sse", "szse"], default="all", help="回溯市场范围"
    )

    p_export = sub.add_parser("export", help="从本地数据库重新生成指定日期的汇总 CSV")
    p_export.add_argument("--date", help="导出指定交易日 YYYYMMDD")

    sub.add_parser("status", help="查看本地数据库统计与同步记录")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logger = setup_logging(verbose=args.verbose)
    try:
        if args.command == "daily":
            run_daily(catchup=args.catchup)
        elif args.command == "backfill":
            run_backfill(
                start_date=args.start,
                end_date=args.end,
                market=args.market,
            )
        elif args.command == "export":
            run_export(trade_date=args.date)
        elif args.command == "status":
            run_status()
        return 0
    except Exception as exc:
        logger.exception("执行失败: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""单只股票实时行情、分时、K线分析与本地缓存数据引擎（纯 Python 标准库）。"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import logging
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STOCK_DB_PATH = DATA_DIR / "stock_cache.db"
ETF_DB_PATH = DATA_DIR / "etf_shares.db"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

TENCENT_QUOTE_URL = "https://qt.gtimg.cn/q={symbols}"
TENCENT_SMARTBOX_URL = "https://smartbox.gtimg.cn/s3/"
TENCENT_KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
TENCENT_MINUTE_URL = "https://web.ifzq.gtimg.cn/appstock/app/minute/query"

EASTMONEY_QUOTE_URL = "https://push2.eastmoney.com/api/qt/stock/get"
EASTMONEY_KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
EASTMONEY_TRENDS_URL = "https://push2his.eastmoney.com/api/qt/stock/trends2/get"
EASTMONEY_FFLOW_DAY_URL = "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get"
EASTMONEY_SUGGEST_URL = "https://searchapi.eastmoney.com/api/suggest/get"

SINA_FUNDFLOW_RT_URL = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssi_ssfx_flzjtj"
SINA_FUNDFLOW_HIST_URL = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_qsfx_lscjfb"
TENCENT_PK_URL = "https://qt.gtimg.cn/q=s_pk{symbol}"

EASTMONEY_UT = "fa5fd1943c7b386f172d6893dbfba10b"
EASTMONEY_SUGGEST_TOKEN = "D43BF722C8E33BDC906FB84D85E326E8"

VALID_PERIODS = {"day", "week", "month"}
VALID_ADJUSTS = {"qfq", "hfq", "none"}

BJ_PREFIXES = ("920", "83", "87", "88", "43")
US_TENCENT_SUFFIX_TO_EM = {
    "OQ": "105",
    "O": "105",
    "N": "106",
    "A": "107",
    "AM": "107",
}

POPULAR_STOCKS: list[dict[str, str]] = [
    {"symbol": "sh600519", "market": "sh", "market_label": "沪市", "code": "600519", "name": "贵州茅台", "sec_type": "GP-A"},
    {"symbol": "sz300750", "market": "sz", "market_label": "深市", "code": "300750", "name": "宁德时代", "sec_type": "GP-A"},
    {"symbol": "sz000001", "market": "sz", "market_label": "深市", "code": "000001", "name": "平安银行", "sec_type": "GP-A"},
    {"symbol": "sh601318", "market": "sh", "market_label": "沪市", "code": "601318", "name": "中国平安", "sec_type": "GP-A"},
    {"symbol": "sz002594", "market": "sz", "market_label": "深市", "code": "002594", "name": "比亚迪", "sec_type": "GP-A"},
    {"symbol": "sh600036", "market": "sh", "market_label": "沪市", "code": "600036", "name": "招商银行", "sec_type": "GP-A"},
    {"symbol": "sh688981", "market": "sh", "market_label": "沪市", "code": "688981", "name": "中芯国际", "sec_type": "GP-A"},
    {"symbol": "sh510300", "market": "sh", "market_label": "沪ETF", "code": "510300", "name": "沪深300ETF", "sec_type": "ETF"},
    {"symbol": "sz159915", "market": "sz", "market_label": "深ETF", "code": "159915", "name": "创业板ETF", "sec_type": "ETF"},
    {"symbol": "hk00700", "market": "hk", "market_label": "港股", "code": "00700", "name": "腾讯控股", "sec_type": "HK"},
    {"symbol": "hk09988", "market": "hk", "market_label": "港股", "code": "09988", "name": "阿里巴巴-W", "sec_type": "HK"},
    {"symbol": "usAAPL", "market": "us", "market_label": "美股", "code": "AAPL", "name": "苹果", "sec_type": "US"},
    {"symbol": "usNVDA", "market": "us", "market_label": "美股", "code": "NVDA", "name": "英伟达", "sec_type": "US"},
]

_UNICODE_ESCAPE_RE = re.compile(r"\\u([0-9a-fA-F]{4})")
_SMARTBOX_HINT_RE = re.compile(r'v_hint\s*=\s*"([^"]*)"')
_TENCENT_QUOTE_RE = re.compile(r'v_[^=]+="([^"]*)"')
_TENCENT_PK_RE = re.compile(r'v_s_pk[^=]+="([^"]*)"')
_JSON_OBJECT_RE = re.compile(r"(\{.*\})", re.S)

HttpFetcher = Callable[[str, dict[str, str]], bytes]


def _to_float(val: Any) -> float | None:
    """将常见行情字段字符串安全转换为浮点数。"""
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    text = str(val).strip().replace(",", "")
    if text in ("", "-", "--", "null", "None", "nan", "NaN"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _to_int(val: Any) -> int | None:
    """安全转换为整数。"""
    f = _to_float(val)
    return int(round(f)) if f is not None else None


def http_get_bytes(
    url: str,
    headers: dict[str, str],
    timeout: int = 12,
    retries: int = 2,
    backoff: float = 1.0,
) -> bytes:
    """带重试与退避的 HTTP GET 请求（纯标准库 urllib）。"""
    logger = logging.getLogger("stock_data")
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
                logger.warning("请求失败 (%s/%s): %s -> %s", attempt, retries, url, exc)
                time.sleep(delay)
    raise RuntimeError(f"请求失败: {url} -> {last_exc}") from last_exc


def _build_canonical(
    market: str,
    code: str,
    secid_override: str | None = None,
) -> dict[str, str]:
    """根据市场与代码构建标准化证券标识字典。"""
    if market == "sh":
        is_etf = code.startswith(("51", "56", "58"))
        return {
            "symbol": f"sh{code}",
            "market": "sh",
            "code": code,
            "secid": secid_override or f"1.{code}",
            "market_label": "沪ETF" if is_etf else "沪市",
            "currency": "CNY",
            "volume_unit": "手",
        }
    if market == "sz":
        is_etf = code.startswith("15")
        return {
            "symbol": f"sz{code}",
            "market": "sz",
            "code": code,
            "secid": secid_override or f"0.{code}",
            "market_label": "深ETF" if is_etf else "深市",
            "currency": "CNY",
            "volume_unit": "手",
        }
    if market == "bj":
        return {
            "symbol": f"bj{code}",
            "market": "bj",
            "code": code,
            "secid": secid_override or f"0.{code}",
            "market_label": "北交所",
            "currency": "CNY",
            "volume_unit": "手",
        }
    if market == "hk":
        padded = code.zfill(5)
        return {
            "symbol": f"hk{padded}",
            "market": "hk",
            "code": padded,
            "secid": secid_override or f"116.{padded}",
            "market_label": "港股",
            "currency": "HKD",
            "volume_unit": "股",
        }
    if market == "us":
        upper_code = code.upper()
        return {
            "symbol": f"us{upper_code}",
            "market": "us",
            "code": upper_code,
            "secid": secid_override or f"105.{upper_code}",
            "market_label": "美股",
            "currency": "USD",
            "volume_unit": "股",
        }
    raise ValueError(f"不支持的市场: {market}")


def normalize_symbol(raw: str) -> dict[str, str] | None:
    """将用户输入的代码（含前缀/后缀/secid/裸代码）规范化，非代码返回 None。"""
    if not raw:
        return None
    s = raw.strip()
    if not s:
        return None

    # 1. Eastmoney secid 格式: 1.600519 / 0.000001 / 116.00700 / 105.AAPL / 106.BABA
    m_secid = re.fullmatch(r"(\d{1,3})\.([A-Za-z0-9.\-]+)", s)
    if m_secid:
        mkt_num, code_part = m_secid.group(1), m_secid.group(2)
        if mkt_num == "1" and re.fullmatch(r"\d{6}", code_part):
            return _build_canonical("sh", code_part, secid_override=f"1.{code_part}")
        if mkt_num == "0" and re.fullmatch(r"\d{6}", code_part):
            mkt = "bj" if code_part.startswith(BJ_PREFIXES) else "sz"
            return _build_canonical(mkt, code_part, secid_override=f"0.{code_part}")
        if mkt_num == "116" and re.fullmatch(r"\d{1,5}", code_part):
            padded = code_part.zfill(5)
            return _build_canonical("hk", padded, secid_override=f"116.{padded}")
        if mkt_num in ("105", "106", "107") and re.fullmatch(r"[A-Za-z][A-Za-z0-9.\-]{0,11}", code_part):
            upper_c = code_part.upper()
            return _build_canonical("us", upper_c, secid_override=f"{mkt_num}.{upper_c}")

    # 2. 常见前缀格式: sh600519 / sz000001 / bj830799 / hk00700 / usAAPL
    m_cn_pref = re.fullmatch(r"(sh|sz|bj)\.?(\d{6})", s, re.I)
    if m_cn_pref:
        return _build_canonical(m_cn_pref.group(1).lower(), m_cn_pref.group(2))

    m_hk_pref = re.fullmatch(r"hk\.?(\d{1,5})", s, re.I)
    if m_hk_pref:
        return _build_canonical("hk", m_hk_pref.group(1))

    if s.lower().startswith("us."):
        us_code = s[3:]
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9.\-]{0,11}", us_code):
            return _build_canonical("us", us_code)
    elif s.startswith("us") and len(s) > 2:
        us_code = s[2:]
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9.\-]{0,11}", us_code):
            return _build_canonical("us", us_code)

    # 3. 后缀格式: 600519.SH / 700.HK / AAPL.US
    m_cn_suf = re.fullmatch(r"(\d{6})\.(sh|sz|bj)", s, re.I)
    if m_cn_suf:
        return _build_canonical(m_cn_suf.group(2).lower(), m_cn_suf.group(1))

    m_hk_suf = re.fullmatch(r"(\d{1,5})\.hk", s, re.I)
    if m_hk_suf:
        return _build_canonical("hk", m_hk_suf.group(1))

    m_us_suf = re.fullmatch(r"([A-Za-z][A-Za-z0-9.\-]{0,11})\.us", s, re.I)
    if m_us_suf:
        return _build_canonical("us", m_us_suf.group(1))

    # 4. 裸 6 位 A 股/ETF/北交所代码
    if re.fullmatch(r"\d{6}", s):
        if s.startswith(BJ_PREFIXES):
            return _build_canonical("bj", s)
        if s.startswith(("6", "5", "9")):
            return _build_canonical("sh", s)
        if s.startswith(("0", "1", "2", "3")):
            return _build_canonical("sz", s)
        return None

    # 5. 裸 5 位港股代码
    if re.fullmatch(r"\d{5}", s):
        return _build_canonical("hk", s)

    # 6. 裸美股英文 Ticker
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9.\-]{0,7}", s):
        return _build_canonical("us", s)

    return None


def _format_tencent_timestamp(raw_ts: str) -> str:
    ts = raw_ts.strip()
    if len(ts) == 14 and ts.isdigit():
        return f"{ts[:4]}-{ts[4:6]}-{ts[6:8]} {ts[8:10]}:{ts[10:12]}:{ts[12:14]}"
    return ts


def parse_tencent_smartbox(text: str) -> list[dict[str, str]]:
    """解析腾讯智能搜索提示 v_hint 字符串，安全解码 \\uXXXX 转义。"""
    match = _SMARTBOX_HINT_RE.search(text)
    if not match:
        return []
    raw_hint = match.group(1).strip()
    if not raw_hint or raw_hint == "N":
        return []

    decoded = _UNICODE_ESCAPE_RE.sub(lambda m: chr(int(m.group(1), 16)), raw_hint)
    results: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in decoded.split("^"):
        fields = row.split("~")
        if len(fields) < 3:
            continue
        mkt = fields[0].strip().lower()
        code = fields[1].strip()
        name = fields[2].strip()
        pinyin = fields[3].strip() if len(fields) > 3 else ""
        sec_type = fields[4].strip() if len(fields) > 4 else ""
        if mkt not in ("sh", "sz", "bj", "hk", "us") or not code or not name:
            continue
        canonical = None
        if mkt == "us" and "." in code:
            base_code, suf = code.rsplit(".", 1)
            em_mkt = US_TENCENT_SUFFIX_TO_EM.get(suf.upper())
            if em_mkt and base_code:
                canonical = _build_canonical(
                    "us",
                    base_code,
                    secid_override=f"{em_mkt}.{base_code.upper()}",
                )
            elif base_code:
                code = base_code
        if canonical is None:
            canonical = normalize_symbol(f"{mkt}{code}")
        if not canonical or canonical["symbol"] in seen:
            continue
        seen.add(canonical["symbol"])
        results.append(
            {
                "symbol": canonical["symbol"],
                "market": canonical["market"],
                "market_label": canonical["market_label"],
                "code": canonical["code"],
                "secid": canonical["secid"],
                "name": name,
                "pinyin": pinyin,
                "sec_type": sec_type,
            }
        )
    return results


def parse_eastmoney_suggest(payload: dict[str, Any]) -> list[dict[str, str]]:
    """解析东方财富搜索建议 JSON。"""
    rows = (payload.get("QuotationCodeTable") or {}).get("Data") or []
    results: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in rows:
        quote_id = str(item.get("QuoteID") or "").strip()
        code = str(item.get("Code") or "").strip()
        name = str(item.get("Name") or "").strip()
        sec_type = str(item.get("SecurityTypeName") or "").strip()
        canonical = normalize_symbol(quote_id) if quote_id else None
        if not canonical and code:
            canonical = normalize_symbol(code)
        if not canonical or not name or canonical["symbol"] in seen:
            continue
        seen.add(canonical["symbol"])
        results.append(
            {
                "symbol": canonical["symbol"],
                "market": canonical["market"],
                "market_label": canonical["market_label"],
                "code": canonical["code"],
                "secid": canonical["secid"],
                "name": name,
                "pinyin": str(item.get("PinYin") or "").strip(),
                "sec_type": sec_type,
            }
        )
    return results


def _parse_order_levels(fields: list[str], start_idx: int) -> list[dict[str, float | int]]:
    """解析腾讯盘口五档买卖价量。"""
    levels: list[dict[str, float | int]] = []
    for lvl in range(5):
        p_idx = start_idx + lvl * 2
        v_idx = p_idx + 1
        if v_idx >= len(fields):
            break
        price = _to_float(fields[p_idx])
        vol = _to_float(fields[v_idx])
        if (price is None or price == 0.0) and (vol is None or vol == 0.0):
            continue
        levels.append(
            {
                "level": lvl + 1,
                "price": price if price is not None else 0.0,
                "volume": vol if vol is not None else 0.0,
            }
        )
    return levels


def parse_tencent_quote(
    text: str, canonical: dict[str, str], allow_fallback: bool = True
) -> dict[str, Any] | None:
    """按市场分支解析腾讯 qt.gtimg.cn 行情快照，避免跨市场字段错位。"""
    sym = canonical["symbol"]
    specific = re.search(rf"\bv_{re.escape(sym)}\s*=\s*\"([^\"]*)\"", text, re.I)
    match = specific if (specific or not allow_fallback) else _TENCENT_QUOTE_RE.search(text)
    if not match:
        return None
    raw = match.group(1).strip()
    if not raw:
        return None
    fields = raw.split("~")
    if len(fields) < 35 or not fields[1].strip():
        return None

    market = canonical["market"]
    name = fields[1].strip()
    code = (fields[2] or canonical["code"]).strip()
    price = _to_float(fields[3])
    prev_close = _to_float(fields[4])
    open_p = _to_float(fields[5])
    volume = _to_float(fields[6])
    timestamp = _format_tencent_timestamp(fields[30])
    change = _to_float(fields[31])
    pct_change = _to_float(fields[32])
    high_p = _to_float(fields[33])
    low_p = _to_float(fields[34])

    suspended_or_preopen = False
    if (price is None or price == 0.0) and prev_close is not None and prev_close > 0:
        price = prev_close
        change = 0.0
        pct_change = 0.0
        suspended_or_preopen = True

    outer_vol: float | None = None
    inner_vol: float | None = None
    bids: list[dict[str, float | int]] = []
    asks: list[dict[str, float | int]] = []
    amount_wan: float | None = None
    turnover_rate: float | None = None
    pe_ttm: float | None = None
    amplitude: float | None = _to_float(fields[43]) if len(fields) > 43 else None
    circ_mv_yi: float | None = _to_float(fields[44]) if len(fields) > 44 else None
    total_mv_yi: float | None = _to_float(fields[45]) if len(fields) > 45 else None
    pb: float | None = None
    limit_up: float | None = None
    limit_down: float | None = None
    vol_ratio: float | None = None
    high_52w: float | None = None
    low_52w: float | None = None
    english_name: str | None = None

    if market in ("sh", "sz", "bj"):
        outer_vol = _to_float(fields[7])
        inner_vol = _to_float(fields[8])
        bids = _parse_order_levels(fields, 9)
        asks = _parse_order_levels(fields, 19)
        amount_wan = _to_float(fields[37]) if len(fields) > 37 else None
        turnover_rate = _to_float(fields[38]) if len(fields) > 38 else None
        pe_ttm = _to_float(fields[39]) if len(fields) > 39 else None
        pb = _to_float(fields[46]) if len(fields) > 46 else None
        limit_up = _to_float(fields[47]) if len(fields) > 47 else None
        limit_down = _to_float(fields[48]) if len(fields) > 48 else None
        vol_ratio = _to_float(fields[49]) if len(fields) > 49 else None
    else:
        # 港股/美股：fields[46] 为英文名称，fields[48..49] 为 52 周高低
        raw_amt = _to_float(fields[37]) if len(fields) > 37 else None
        if raw_amt is not None and volume and price and volume > 0 and price > 0:
            est_amt = volume * price
            if 0.05 <= (raw_amt / est_amt) <= 20.0:
                amount_wan = round(raw_amt / 10000.0, 2)
            else:
                amount_wan = raw_amt
        else:
            amount_wan = raw_amt
        turnover_rate = _to_float(fields[38]) if len(fields) > 38 else None
        pe_ttm = _to_float(fields[39]) if len(fields) > 39 else None
        if len(fields) > 46 and fields[46].strip():
            english_name = fields[46].strip()
        high_52w = _to_float(fields[48]) if len(fields) > 48 else None
        low_52w = _to_float(fields[49]) if len(fields) > 49 else None
        if market == "hk" and len(fields) > 58:
            pb = _to_float(fields[58])

    if change is None and price is not None and prev_close is not None:
        change = round(price - prev_close, 4)
    if pct_change is None and change is not None and prev_close is not None and prev_close > 0:
        pct_change = round((change / prev_close) * 100.0, 2)
    if amplitude is None and high_p is not None and low_p is not None and prev_close is not None and prev_close > 0:
        amplitude = round(((high_p - low_p) / prev_close) * 100.0, 2)

    return {
        "symbol": sym,
        "market": market,
        "market_label": canonical["market_label"],
        "code": code,
        "secid": canonical["secid"],
        "name": name,
        "english_name": english_name,
        "currency": canonical["currency"],
        "volume_unit": canonical["volume_unit"],
        "price": price,
        "prev_close": prev_close,
        "open": open_p,
        "high": high_p,
        "low": low_p,
        "change": change,
        "pct_change": pct_change,
        "amplitude": amplitude,
        "volume": volume,
        "amount_wan": amount_wan,
        "turnover_rate": turnover_rate,
        "vol_ratio": vol_ratio,
        "pe_ttm": pe_ttm,
        "pb": pb,
        "total_mv_yi": total_mv_yi,
        "circ_mv_yi": circ_mv_yi,
        "limit_up": limit_up,
        "limit_down": limit_down,
        "high_52w": high_52w,
        "low_52w": low_52w,
        "outer_vol": outer_vol,
        "inner_vol": inner_vol,
        "bids": bids,
        "asks": asks,
        "industry": None,
        "timestamp": timestamp or dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "suspended_or_preopen": suspended_or_preopen,
        "source": "tencent",
    }


def parse_eastmoney_quote(payload: dict[str, Any], canonical: dict[str, str]) -> dict[str, Any] | None:
    """解析东方财富 push2 /stock/get 行情 JSON（fltt=2）。"""
    data = payload.get("data")
    if not isinstance(data, dict) or not data:
        return None

    name = str(data.get("f58") or "").strip()
    if not name:
        return None

    code = str(data.get("f57") or canonical["code"]).strip()
    price = _to_float(data.get("f43"))
    prev_close = _to_float(data.get("f60"))
    open_p = _to_float(data.get("f46"))
    high_p = _to_float(data.get("f44"))
    low_p = _to_float(data.get("f45"))
    volume = _to_float(data.get("f47"))
    raw_amt = _to_float(data.get("f48"))
    amount_wan = round(raw_amt / 10000.0, 2) if raw_amt is not None else None
    change = _to_float(data.get("f169"))
    pct_change = _to_float(data.get("f170"))
    amplitude = _to_float(data.get("f171"))
    vol_ratio = _to_float(data.get("f50"))
    pe_ttm = _to_float(data.get("f162"))
    pb = _to_float(data.get("f167"))
    turnover_rate = _to_float(data.get("f168"))
    raw_total_mv = _to_float(data.get("f116"))
    raw_circ_mv = _to_float(data.get("f117"))
    total_mv_yi = round(raw_total_mv / 1e8, 2) if raw_total_mv is not None else None
    circ_mv_yi = round(raw_circ_mv / 1e8, 2) if raw_circ_mv is not None else None
    limit_up = _to_float(data.get("f51")) if canonical["market"] in ("sh", "sz", "bj") else None
    limit_down = _to_float(data.get("f52")) if canonical["market"] in ("sh", "sz", "bj") else None
    industry = str(data.get("f127") or "").strip() or None

    suspended_or_preopen = False
    if (price is None or price == 0.0) and prev_close is not None and prev_close > 0:
        price = prev_close
        change = 0.0
        pct_change = 0.0
        suspended_or_preopen = True

    if change is None and price is not None and prev_close is not None:
        change = round(price - prev_close, 4)
    if pct_change is None and change is not None and prev_close is not None and prev_close > 0:
        pct_change = round((change / prev_close) * 100.0, 2)
    if amplitude is None and high_p is not None and low_p is not None and prev_close is not None and prev_close > 0:
        amplitude = round(((high_p - low_p) / prev_close) * 100.0, 2)

    return {
        "symbol": canonical["symbol"],
        "market": canonical["market"],
        "market_label": canonical["market_label"],
        "code": code,
        "secid": canonical["secid"],
        "name": name,
        "english_name": None,
        "currency": canonical["currency"],
        "volume_unit": canonical["volume_unit"],
        "price": price,
        "prev_close": prev_close,
        "open": open_p,
        "high": high_p,
        "low": low_p,
        "change": change,
        "pct_change": pct_change,
        "amplitude": amplitude,
        "volume": volume,
        "amount_wan": amount_wan,
        "turnover_rate": turnover_rate,
        "vol_ratio": vol_ratio,
        "pe_ttm": pe_ttm,
        "pb": pb,
        "total_mv_yi": total_mv_yi,
        "circ_mv_yi": circ_mv_yi,
        "limit_up": limit_up,
        "limit_down": limit_down,
        "high_52w": None,
        "low_52w": None,
        "outer_vol": None,
        "inner_vol": None,
        "bids": [],
        "asks": [],
        "industry": industry,
        "timestamp": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "suspended_or_preopen": suspended_or_preopen,
        "source": "eastmoney",
    }


def parse_tencent_kline(text: str, symbol: str) -> list[dict[str, Any]]:
    """解析腾讯 fqkline/get 历史 K 线数据（仅读取前 6 列以忽略除权除息附加字典）。"""
    match = _JSON_OBJECT_RE.search(text)
    if not match:
        return []
    payload = json.loads(match.group(1))
    if payload.get("code") not in (0, None):
        return []
    data_map = payload.get("data")
    if not isinstance(data_map, dict) or not data_map:
        return []

    stock_obj = data_map.get(symbol)
    if not isinstance(stock_obj, dict):
        first_val = next(iter(data_map.values()), None)
        stock_obj = first_val if isinstance(first_val, dict) else None
    if not stock_obj:
        return []

    candidate_keys = (
        "qfqday", "hfqday", "day",
        "qfqweek", "hfqweek", "week",
        "qfqmonth", "hfqmonth", "month",
    )
    raw_bars = None
    for k in candidate_keys:
        if isinstance(stock_obj.get(k), list) and stock_obj[k]:
            raw_bars = stock_obj[k]
            break
    if not raw_bars:
        return []

    bars: list[dict[str, Any]] = []
    for row in raw_bars:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            continue
        date_s, o_raw, c_raw, h_raw, l_raw, v_raw = row[:6]
        o_val = _to_float(o_raw)
        c_val = _to_float(c_raw)
        h_val = _to_float(h_raw)
        l_val = _to_float(l_raw)
        v_val = _to_float(v_raw)
        if not date_s or None in (o_val, c_val, h_val, l_val):
            continue
        bars.append(
            {
                "date": str(date_s).strip(),
                "open": o_val,
                "close": c_val,
                "high": h_val,
                "low": l_val,
                "volume": v_val if v_val is not None else 0.0,
                "amount_wan": None,
                "amplitude": None,
                "pct_change": None,
                "change": None,
                "turnover_rate": None,
            }
        )
    return bars


def parse_eastmoney_kline(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """解析东方财富 push2his K 线 JSON。"""
    data = payload.get("data") or {}
    klines = data.get("klines") or []
    bars: list[dict[str, Any]] = []
    for line in klines:
        parts = str(line).split(",")
        if len(parts) < 6:
            continue
        o_val = _to_float(parts[1])
        c_val = _to_float(parts[2])
        h_val = _to_float(parts[3])
        l_val = _to_float(parts[4])
        v_val = _to_float(parts[5])
        if not parts[0].strip() or None in (o_val, c_val, h_val, l_val):
            continue
        amt_raw = _to_float(parts[6]) if len(parts) > 6 else None
        bars.append(
            {
                "date": parts[0].strip(),
                "open": o_val,
                "close": c_val,
                "high": h_val,
                "low": l_val,
                "volume": v_val if v_val is not None else 0.0,
                "amount_wan": round(amt_raw / 10000.0, 2) if amt_raw is not None else None,
                "amplitude": _to_float(parts[7]) if len(parts) > 7 else None,
                "pct_change": _to_float(parts[8]) if len(parts) > 8 else None,
                "change": _to_float(parts[9]) if len(parts) > 9 else None,
                "turnover_rate": _to_float(parts[10]) if len(parts) > 10 else None,
            }
        )
    return bars


def parse_tencent_minute(payload: dict[str, Any], symbol: str) -> dict[str, Any]:
    """解析腾讯分时走势数据，计算每分钟增量成交量与均价线。"""
    data_map = payload.get("data") or {}
    stock_obj = data_map.get(symbol)
    if not isinstance(stock_obj, dict) and data_map:
        first_val = next(iter(data_map.values()), None)
        stock_obj = first_val if isinstance(first_val, dict) else None
    if not stock_obj:
        return {"symbol": symbol, "trade_date": None, "prev_close": None, "source": "tencent", "points": []}

    inner = stock_obj.get("data") or {}
    raw_date = str(inner.get("date") or "").strip()
    if len(raw_date) == 8 and raw_date.isdigit():
        trade_date = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
    else:
        trade_date = raw_date or None

    qt_map = stock_obj.get("qt") or {}
    qt_row = qt_map.get(symbol)
    if not isinstance(qt_row, list) and qt_map:
        first_qt = next(iter(qt_map.values()), None)
        qt_row = first_qt if isinstance(first_qt, list) else []
    prev_close = _to_float(qt_row[4]) if qt_row and len(qt_row) > 4 else None

    raw_lines = inner.get("data") or []
    points: list[dict[str, Any]] = []
    prev_cum_vol = 0.0
    price_sum = 0.0
    for idx, line in enumerate(raw_lines):
        parts = str(line).strip().split()
        if len(parts) < 2:
            continue
        hhmm = parts[0]
        time_label = f"{hhmm[:2]}:{hhmm[2:4]}" if len(hhmm) == 4 and hhmm.isdigit() else hhmm
        price = _to_float(parts[1])
        if price is None:
            continue
        cum_vol = _to_float(parts[2]) if len(parts) > 2 else None
        cum_amt = _to_float(parts[3]) if len(parts) > 3 else None

        inc_vol = 0.0
        if cum_vol is not None:
            inc_vol = max(0.0, cum_vol - prev_cum_vol)
            prev_cum_vol = cum_vol

        price_sum += price
        running_mean = price_sum / (idx + 1)

        avg_price = running_mean
        if cum_vol is not None and cum_vol > 0 and cum_amt is not None and cum_amt > 0 and price > 0:
            cand_lot = cum_amt / (cum_vol * 100.0)
            cand_share = cum_amt / cum_vol
            best_cand = min((cand_lot, cand_share), key=lambda c: abs(c - price))
            if 0.2 <= (best_cand / price) <= 5.0:
                avg_price = best_cand

        points.append(
            {
                "time": time_label,
                "price": round(price, 4),
                "avg_price": round(avg_price, 4),
                "volume": round(inc_vol, 2),
                "cum_volume": cum_vol,
            }
        )

    return {
        "symbol": symbol,
        "trade_date": trade_date,
        "prev_close": prev_close,
        "source": "tencent",
        "points": points,
    }


def parse_eastmoney_trends(payload: dict[str, Any]) -> dict[str, Any]:
    """解析东方财富 trends2/get 分时数据。"""
    data = payload.get("data") or {}
    pre_close = _to_float(data.get("preClose"))
    trends = data.get("trends") or []
    points: list[dict[str, Any]] = []
    trade_date: str | None = None
    price_sum = 0.0
    for idx, line in enumerate(trends):
        parts = str(line).split(",")
        if len(parts) < 3:
            continue
        dt_part = parts[0].strip()
        if " " in dt_part:
            d_str, t_str = dt_part.split(" ", 1)
            if trade_date is None:
                trade_date = d_str
        else:
            t_str = dt_part
        price = _to_float(parts[2])
        if price is None:
            continue
        price_sum += price
        vol = _to_float(parts[5]) if len(parts) > 5 else 0.0
        avg_p = _to_float(parts[7]) if len(parts) > 7 else None
        if avg_p is None:
            avg_p = price_sum / (idx + 1)
        points.append(
            {
                "time": t_str[:5],
                "price": round(price, 4),
                "avg_price": round(avg_p, 4),
                "volume": vol if vol is not None else 0.0,
                "cum_volume": None,
            }
        )
    return {
        "trade_date": trade_date,
        "prev_close": pre_close,
        "source": "eastmoney",
        "points": points,
    }


def enrich_kline_series(bars: list[dict[str, Any]]) -> dict[str, Any]:
    """为 K 线序列补充涨跌幅、MA5/10/20/60、MACD(12,26,9)、RSI14 与区间统计。"""
    dedup: dict[str, dict[str, Any]] = {}
    for b in bars:
        dedup[b["date"]] = dict(b)
    sorted_bars = [dedup[d] for d in sorted(dedup.keys())]

    if not sorted_bars:
        return {
            "bars": [],
            "summary": {
                "first_date": None,
                "latest_date": None,
                "count": 0,
                "latest_close": None,
                "period_high": None,
                "period_low": None,
                "period_return_pct": None,
                "avg_volume": None,
                "high_52w": None,
                "low_52w": None,
                "percentile_52w": None,
            },
        }

    closes = [float(b["close"]) for b in sorted_bars]
    n = len(sorted_bars)

    # MACD (12, 26, 9)
    ema12 = closes[0]
    ema26 = closes[0]
    dea = 0.0
    macd_dif: list[float] = []
    macd_dea: list[float] = []
    macd_hist: list[float] = []
    k12 = 2.0 / 13.0
    k26 = 2.0 / 27.0
    k9 = 2.0 / 10.0

    for i, c in enumerate(closes):
        if i > 0:
            ema12 = c * k12 + ema12 * (1.0 - k12)
            ema26 = c * k26 + ema26 * (1.0 - k26)
        dif = ema12 - ema26
        dea = dif if i == 0 else (dif * k9 + dea * (1.0 - k9))
        hist = (dif - dea) * 2.0
        macd_dif.append(round(dif, 4))
        macd_dea.append(round(dea, 4))
        macd_hist.append(round(hist, 4))

    # RSI(14) Wilder 平滑
    rsi14: list[float | None] = [None] * n
    if n > 14:
        gains: list[float] = []
        losses: list[float] = []
        for i in range(1, 15):
            diff = closes[i] - closes[i - 1]
            gains.append(max(0.0, diff))
            losses.append(max(0.0, -diff))
        avg_gain = sum(gains) / 14.0
        avg_loss = sum(losses) / 14.0
        for i in range(14, n):
            if i > 14:
                diff = closes[i] - closes[i - 1]
                avg_gain = (avg_gain * 13.0 + max(0.0, diff)) / 14.0
                avg_loss = (avg_loss * 13.0 + max(0.0, -diff)) / 14.0
            if avg_loss == 0.0:
                rsi14[i] = 100.0 if avg_gain > 0.0 else 50.0
            else:
                rs = avg_gain / avg_loss
                rsi14[i] = round(100.0 - (100.0 / (1.0 + rs)), 2)

    enriched: list[dict[str, Any]] = []
    for i, bar in enumerate(sorted_bars):
        prev_c = closes[i - 1] if i > 0 else None
        if bar.get("change") is None and prev_c is not None:
            bar["change"] = round(bar["close"] - prev_c, 4)
        if bar.get("pct_change") is None and prev_c is not None and prev_c > 0:
            bar["pct_change"] = round(((bar["close"] - prev_c) / prev_c) * 100.0, 2)
        if bar.get("amplitude") is None and prev_c is not None and prev_c > 0:
            bar["amplitude"] = round(((bar["high"] - bar["low"]) / prev_c) * 100.0, 2)

        def ma_val(win: int) -> float | None:
            if i + 1 < win:
                return None
            return round(sum(closes[i + 1 - win : i + 1]) / win, 3)

        bar["ma5"] = ma_val(5)
        bar["ma10"] = ma_val(10)
        bar["ma20"] = ma_val(20)
        bar["ma60"] = ma_val(60)
        bar["macd_dif"] = macd_dif[i]
        bar["macd_dea"] = macd_dea[i]
        bar["macd_hist"] = macd_hist[i]
        bar["rsi14"] = rsi14[i]
        enriched.append(bar)

    first_close = closes[0]
    latest_close = closes[-1]
    period_high = max(b["high"] for b in enriched)
    period_low = min(b["low"] for b in enriched)
    period_ret = (
        round(((latest_close - first_close) / first_close) * 100.0, 2)
        if first_close > 0
        else None
    )
    avg_vol = round(sum(b["volume"] for b in enriched) / n, 2)

    recent_250 = enriched[-250:]
    high_52w = round(max(b["high"] for b in recent_250), 3)
    low_52w = round(min(b["low"] for b in recent_250), 3)
    if high_52w > low_52w:
        pct_52w = round(((latest_close - low_52w) / (high_52w - low_52w)) * 100.0, 1)
    else:
        pct_52w = 50.0

    return {
        "bars": enriched,
        "summary": {
            "first_date": enriched[0]["date"],
            "latest_date": enriched[-1]["date"],
            "count": n,
            "latest_close": round(latest_close, 4),
            "period_high": round(period_high, 4),
            "period_low": round(period_low, 4),
            "period_return_pct": period_ret,
            "avg_volume": avg_vol,
            "high_52w": high_52w,
            "low_52w": low_52w,
            "percentile_52w": pct_52w,
        },
    }


def _round_wan(val_yuan: float | None) -> float | None:
    """将人民币元金额转换为万元并保留两位小数。"""
    if val_yuan is None:
        return None
    return round(val_yuan / 10000.0, 2)


def _calc_pct(part: float | None, total: float | None) -> float | None:
    if part is None or total is None or total <= 0:
        return None
    return round((part / total) * 100.0, 2)


def _build_actor_summary(
    buy_yuan: float | None,
    sell_yuan: float | None,
    net_yuan: float | None,
    total_yuan: float | None,
    net_pct_override: float | None = None,
) -> dict[str, Any]:
    """构造主力或散户买卖净流入摘要（万元与占比）。"""
    if net_yuan is None and buy_yuan is not None and sell_yuan is not None:
        net_yuan = buy_yuan - sell_yuan
    net_pct = (
        round(net_pct_override, 2)
        if net_pct_override is not None
        else _calc_pct(net_yuan, total_yuan)
    )
    return {
        "buy_wan": _round_wan(buy_yuan),
        "sell_wan": _round_wan(sell_yuan),
        "net_wan": _round_wan(net_yuan),
        "net_pct": net_pct,
        "buy_pct": _calc_pct(buy_yuan, total_yuan),
        "sell_pct": _calc_pct(sell_yuan, total_yuan),
    }


def _build_tier_entry(
    label: str,
    buy_yuan: float | None,
    sell_yuan: float | None,
    net_yuan: float | None,
    total_yuan: float | None,
    net_pct_override: float | None = None,
) -> dict[str, Any]:
    """构造单一资金档位（超大单/大单/中单/小单）的买卖净流结构。"""
    if net_yuan is None and buy_yuan is not None and sell_yuan is not None:
        net_yuan = buy_yuan - sell_yuan
    net_pct = (
        round(net_pct_override, 2)
        if net_pct_override is not None
        else _calc_pct(net_yuan, total_yuan)
    )
    return {
        "label": label,
        "buy_wan": _round_wan(buy_yuan),
        "sell_wan": _round_wan(sell_yuan),
        "net_wan": _round_wan(net_yuan),
        "net_pct": net_pct,
    }


def parse_sina_realtime_fundflow(payload: Any) -> dict[str, Any] | None:
    """解析新浪实时分类资金流向 JSON（主力=超大单r0+大单r1，散户=中单r2+小单r3）。"""
    if not isinstance(payload, dict) or not payload:
        return None

    r0_in = _to_float(payload.get("r0_in"))
    r0_out = _to_float(payload.get("r0_out"))
    r0 = _to_float(payload.get("r0"))
    r1_in = _to_float(payload.get("r1_in"))
    r1_out = _to_float(payload.get("r1_out"))
    r1 = _to_float(payload.get("r1"))
    r2_in = _to_float(payload.get("r2_in"))
    r2_out = _to_float(payload.get("r2_out"))
    r2 = _to_float(payload.get("r2"))
    r3_in = _to_float(payload.get("r3_in"))
    r3_out = _to_float(payload.get("r3_out"))
    r3 = _to_float(payload.get("r3"))

    total_yuan = (r0 or 0.0) + (r1 or 0.0) + (r2 or 0.0) + (r3 or 0.0)
    gross = (
        (r0_in or 0.0) + (r0_out or 0.0)
        + (r1_in or 0.0) + (r1_out or 0.0)
        + (r2_in or 0.0) + (r2_out or 0.0)
        + (r3_in or 0.0) + (r3_out or 0.0)
    )
    if total_yuan <= 0 and gross <= 0:
        return None

    r0_in_v, r0_out_v = r0_in or 0.0, r0_out or 0.0
    r1_in_v, r1_out_v = r1_in or 0.0, r1_out or 0.0
    r2_in_v, r2_out_v = r2_in or 0.0, r2_out or 0.0
    r3_in_v, r3_out_v = r3_in or 0.0, r3_out or 0.0

    main_buy = r0_in_v + r1_in_v
    main_sell = r0_out_v + r1_out_v
    main_net = main_buy - main_sell
    retail_buy = r2_in_v + r3_in_v
    retail_sell = r2_out_v + r3_out_v
    retail_net = retail_buy - retail_sell
    denom = total_yuan if total_yuan > 0 else (main_buy + main_sell + retail_buy + retail_sell)

    return {
        "date": None,
        "total_amount_wan": _round_wan(denom),
        "main": _build_actor_summary(main_buy, main_sell, main_net, denom),
        "retail": _build_actor_summary(retail_buy, retail_sell, retail_net, denom),
        "tiers": {
            "super_large": _build_tier_entry("超大单", r0_in_v, r0_out_v, r0_in_v - r0_out_v, denom),
            "large": _build_tier_entry("大单", r1_in_v, r1_out_v, r1_in_v - r1_out_v, denom),
            "medium": _build_tier_entry("中单", r2_in_v, r2_out_v, r2_in_v - r2_out_v, denom),
            "small": _build_tier_entry("小单", r3_in_v, r3_out_v, r3_in_v - r3_out_v, denom),
        },
        "pk_ratios": None,
        "source": "sina",
        "methodology": "新浪逐笔主动买卖口径：主力=超大单+大单，散户=中单+小单",
    }


def parse_sina_history_fundflow(payload: Any) -> list[dict[str, Any]]:
    """解析新浪历史资金流向 JSON，按日期升序返回并反推主力/散户买卖金额。"""
    if not isinstance(payload, list):
        return []

    dedup: dict[str, dict[str, Any]] = {}
    for row in payload:
        if not isinstance(row, dict):
            continue
        date_s = str(row.get("opendate") or "").strip()
        if not date_s:
            continue

        r0 = _to_float(row.get("r0")) or 0.0
        r1 = _to_float(row.get("r1")) or 0.0
        r2 = _to_float(row.get("r2")) or 0.0
        r3 = _to_float(row.get("r3")) or 0.0
        r0_net = _to_float(row.get("r0_net")) or 0.0
        r1_net = _to_float(row.get("r1_net")) or 0.0
        r2_net = _to_float(row.get("r2_net")) or 0.0
        r3_net = _to_float(row.get("r3_net")) or 0.0

        total_yuan = r0 + r1 + r2 + r3
        abs_net = abs(r0_net) + abs(r1_net) + abs(r2_net) + abs(r3_net)
        if total_yuan <= 0 and abs_net <= 0:
            continue

        close_val = _to_float(row.get("trade"))
        chg_ratio = _to_float(row.get("changeratio"))
        pct_change = round(chg_ratio * 100.0, 2) if chg_ratio is not None else None

        main_net_yuan = r0_net + r1_net
        retail_net_yuan = r2_net + r3_net
        main_total = r0 + r1
        retail_total = r2 + r3

        main_buy_yuan = (
            max(0.0, (main_total + main_net_yuan) / 2.0)
            if main_total > 0
            else max(0.0, main_net_yuan)
        )
        main_sell_yuan = (
            max(0.0, (main_total - main_net_yuan) / 2.0)
            if main_total > 0
            else max(0.0, -main_net_yuan)
        )
        retail_buy_yuan = (
            max(0.0, (retail_total + retail_net_yuan) / 2.0)
            if retail_total > 0
            else max(0.0, retail_net_yuan)
        )
        retail_sell_yuan = (
            max(0.0, (retail_total - retail_net_yuan) / 2.0)
            if retail_total > 0
            else max(0.0, -retail_net_yuan)
        )

        dedup[date_s] = {
            "date": date_s,
            "close": round(close_val, 3) if close_val is not None else None,
            "pct_change": pct_change,
            "total_amount_wan": _round_wan(total_yuan),
            "main_buy_wan": _round_wan(main_buy_yuan),
            "main_sell_wan": _round_wan(main_sell_yuan),
            "main_net_wan": _round_wan(main_net_yuan),
            "main_net_pct": _calc_pct(main_net_yuan, total_yuan),
            "retail_buy_wan": _round_wan(retail_buy_yuan),
            "retail_sell_wan": _round_wan(retail_sell_yuan),
            "retail_net_wan": _round_wan(retail_net_yuan),
            "retail_net_pct": _calc_pct(retail_net_yuan, total_yuan),
            "super_large_net_wan": _round_wan(r0_net),
            "large_net_wan": _round_wan(r1_net),
            "medium_net_wan": _round_wan(r2_net),
            "small_net_wan": _round_wan(r3_net),
        }

    return [dedup[d] for d in sorted(dedup.keys())]


def parse_eastmoney_realtime_fundflow(payload: Any) -> dict[str, Any] | None:
    """解析东方财富 push2 /stock/get 实时资金流向字段 f135..f149 与 f193..f197。"""
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    if not isinstance(data, dict) or not data:
        return None

    flow_keys = [f"f{i}" for i in range(135, 150)]
    parsed_vals = [_to_float(data.get(k)) for k in flow_keys]
    non_null = [v for v in parsed_vals if v is not None]
    if not non_null or all(v == 0.0 for v in non_null):
        return None

    f48 = _to_float(data.get("f48"))
    f135, f136, f137 = parsed_vals[0] or 0.0, parsed_vals[1] or 0.0, parsed_vals[2]
    f138, f139, f140 = parsed_vals[3] or 0.0, parsed_vals[4] or 0.0, parsed_vals[5]
    f141, f142, f143 = parsed_vals[6] or 0.0, parsed_vals[7] or 0.0, parsed_vals[8]
    f144, f145, f146 = parsed_vals[9] or 0.0, parsed_vals[10] or 0.0, parsed_vals[11]
    f147, f148, f149 = parsed_vals[12] or 0.0, parsed_vals[13] or 0.0, parsed_vals[14]

    f193 = _to_float(data.get("f193"))
    f194 = _to_float(data.get("f194"))
    f195 = _to_float(data.get("f195"))
    f196 = _to_float(data.get("f196"))
    f197 = _to_float(data.get("f197"))

    main_buy = f135
    main_sell = f136
    main_net = f137 if f137 is not None else (main_buy - main_sell)

    retail_buy = f144 + f147
    retail_sell = f145 + f148
    med_net = f146 if f146 is not None else (f144 - f145)
    sml_net = f149 if f149 is not None else (f147 - f148)
    retail_net = med_net + sml_net

    denom = (
        f48
        if (f48 is not None and f48 > 0)
        else max(main_buy + retail_buy, main_sell + retail_sell)
    )
    retail_net_pct_ovr = (
        round(f196 + f197, 2)
        if (f196 is not None and f197 is not None)
        else None
    )

    return {
        "date": None,
        "total_amount_wan": _round_wan(denom),
        "main": _build_actor_summary(
            main_buy, main_sell, main_net, denom, net_pct_override=f193
        ),
        "retail": _build_actor_summary(
            retail_buy, retail_sell, retail_net, denom, net_pct_override=retail_net_pct_ovr
        ),
        "tiers": {
            "super_large": _build_tier_entry("超大单", f138, f139, f140, denom, net_pct_override=f194),
            "large": _build_tier_entry("大单", f141, f142, f143, denom, net_pct_override=f195),
            "medium": _build_tier_entry("中单", f144, f145, f146, denom, net_pct_override=f196),
            "small": _build_tier_entry("小单", f147, f148, f149, denom, net_pct_override=f197),
        },
        "pk_ratios": None,
        "source": "eastmoney",
        "methodology": "东方财富逐单资金口径：主力=超大单+大单，散户=中单+小单",
    }


def parse_eastmoney_history_fundflow(payload: Any) -> list[dict[str, Any]]:
    """解析东方财富 fflow/daykline/get 历史资金流向序列（f51..f63）。"""
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if not isinstance(data, dict):
        return []
    klines = data.get("klines") or []

    dedup: dict[str, dict[str, Any]] = {}
    for line in klines:
        parts = str(line).split(",")
        if len(parts) < 6:
            continue
        date_s = parts[0].strip()
        if not date_s:
            continue

        main_net = _to_float(parts[1])
        small_net = _to_float(parts[2])
        medium_net = _to_float(parts[3])
        large_net = _to_float(parts[4])
        super_large_net = _to_float(parts[5])
        if main_net is None and small_net is None and medium_net is None:
            continue

        main_net_pct = _to_float(parts[6]) if len(parts) > 6 else None
        small_net_pct = _to_float(parts[7]) if len(parts) > 7 else None
        medium_net_pct = _to_float(parts[8]) if len(parts) > 8 else None
        close_val = _to_float(parts[11]) if len(parts) > 11 else None
        pct_change = _to_float(parts[12]) if len(parts) > 12 else None

        retail_net_yuan = (medium_net or 0.0) + (small_net or 0.0)
        retail_net_pct = (
            round(medium_net_pct + small_net_pct, 2)
            if (medium_net_pct is not None and small_net_pct is not None)
            else None
        )

        dedup[date_s] = {
            "date": date_s,
            "close": round(close_val, 3) if close_val is not None else None,
            "pct_change": round(pct_change, 2) if pct_change is not None else None,
            "total_amount_wan": None,
            "main_buy_wan": None,
            "main_sell_wan": None,
            "main_net_wan": _round_wan(main_net),
            "main_net_pct": round(main_net_pct, 2) if main_net_pct is not None else None,
            "retail_buy_wan": None,
            "retail_sell_wan": None,
            "retail_net_wan": _round_wan(retail_net_yuan),
            "retail_net_pct": retail_net_pct,
            "super_large_net_wan": _round_wan(super_large_net),
            "large_net_wan": _round_wan(large_net),
            "medium_net_wan": _round_wan(medium_net),
            "small_net_wan": _round_wan(small_net),
        }

    return [dedup[d] for d in sorted(dedup.keys())]


def parse_tencent_pk_fundflow(
    text: str, amount_wan: float | None = None
) -> dict[str, Any] | None:
    """解析腾讯盘口大单/小单成交占比 s_pk 接口，结合成交额估算主力与散户买卖。"""
    match = _TENCENT_PK_RE.search(text)
    if not match:
        return None
    raw = match.group(1).strip()
    if not raw:
        return None
    parts = raw.split("~")
    if len(parts) < 4:
        return None

    buy_large = _to_float(parts[0])
    buy_small = _to_float(parts[1])
    sell_large = _to_float(parts[2])
    sell_small = _to_float(parts[3])
    if None in (buy_large, buy_small, sell_large, sell_small):
        return None
    assert buy_large is not None and buy_small is not None
    assert sell_large is not None and sell_small is not None
    if (buy_large + buy_small + sell_large + sell_small) <= 0:
        return None

    has_amt = amount_wan is not None and amount_wan > 0
    main_buy_wan = round(amount_wan * buy_large, 2) if has_amt else None  # type: ignore[operator]
    main_sell_wan = round(amount_wan * sell_large, 2) if has_amt else None  # type: ignore[operator]
    main_net_wan = (
        round(main_buy_wan - main_sell_wan, 2)
        if (main_buy_wan is not None and main_sell_wan is not None)
        else None
    )
    retail_buy_wan = round(amount_wan * buy_small, 2) if has_amt else None  # type: ignore[operator]
    retail_sell_wan = round(amount_wan * sell_small, 2) if has_amt else None  # type: ignore[operator]
    retail_net_wan = (
        round(retail_buy_wan - retail_sell_wan, 2)
        if (retail_buy_wan is not None and retail_sell_wan is not None)
        else None
    )

    return {
        "date": None,
        "total_amount_wan": round(amount_wan, 2) if has_amt else None,  # type: ignore[arg-type]
        "main": {
            "buy_wan": main_buy_wan,
            "sell_wan": main_sell_wan,
            "net_wan": main_net_wan,
            "net_pct": round((buy_large - sell_large) * 100.0, 2),
            "buy_pct": round(buy_large * 100.0, 2),
            "sell_pct": round(sell_large * 100.0, 2),
        },
        "retail": {
            "buy_wan": retail_buy_wan,
            "sell_wan": retail_sell_wan,
            "net_wan": retail_net_wan,
            "net_pct": round((buy_small - sell_small) * 100.0, 2),
            "buy_pct": round(buy_small * 100.0, 2),
            "sell_pct": round(sell_small * 100.0, 2),
        },
        "tiers": None,
        "pk_ratios": {
            "buy_large_pct": round(buy_large * 100.0, 2),
            "buy_small_pct": round(buy_small * 100.0, 2),
            "sell_large_pct": round(sell_large * 100.0, 2),
            "sell_small_pct": round(sell_small * 100.0, 2),
        },
        "source": "tencent_pk",
        "methodology": "腾讯盘口大单/小单成交占比口径（两档估算：主力=大单，散户=小单）",
    }


def summarize_fundflow_history(
    history: list[dict[str, Any]],
    today: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """统计 5/10/20 日主力与散户累计净流入及主力连续流入/流出天数（可选融合当日实时净流）。"""
    effective = [dict(r) for r in history]
    includes_today = False
    if isinstance(today, dict) and today.get("date"):
        t_date = str(today["date"])
        t_main = (today.get("main") or {}).get("net_wan")
        t_retail = (today.get("retail") or {}).get("net_wan")
        if t_main is not None:
            if not effective or t_date > str(effective[-1].get("date") or ""):
                effective.append(
                    {
                        "date": t_date,
                        "main_net_wan": t_main,
                        "retail_net_wan": t_retail,
                    }
                )
                includes_today = True
            elif t_date == str(effective[-1].get("date") or ""):
                effective[-1]["main_net_wan"] = t_main
                if t_retail is not None:
                    effective[-1]["retail_net_wan"] = t_retail
                includes_today = True

    if not effective:
        return {
            "days": 0,
            "main_net_5d_wan": None,
            "main_net_10d_wan": None,
            "main_net_20d_wan": None,
            "retail_net_5d_wan": None,
            "retail_net_10d_wan": None,
            "retail_net_20d_wan": None,
            "main_inflow_days_5d": 0,
            "main_streak": 0,
            "includes_today": False,
            "as_of_date": None,
        }

    def sum_window(key: str, win: int) -> float | None:
        vals = [r[key] for r in effective[-win:] if r.get(key) is not None]
        return round(sum(vals), 2) if vals else None

    recent5 = effective[-5:]
    main_inflow_days_5d = sum(
        1 for r in recent5 if r.get("main_net_wan") is not None and r["main_net_wan"] > 0
    )

    main_streak = 0
    last_net = effective[-1].get("main_net_wan")
    if last_net is not None and abs(last_net) > 1e-6:
        sign = 1 if last_net > 0 else -1
        for r in reversed(effective):
            val = r.get("main_net_wan")
            if val is None:
                break
            if (sign > 0 and val > 1e-6) or (sign < 0 and val < -1e-6):
                main_streak += 1
            else:
                break
        main_streak *= sign

    return {
        "days": len(effective),
        "main_net_5d_wan": sum_window("main_net_wan", 5),
        "main_net_10d_wan": sum_window("main_net_wan", 10),
        "main_net_20d_wan": sum_window("main_net_wan", 20),
        "retail_net_5d_wan": sum_window("retail_net_wan", 5),
        "retail_net_10d_wan": sum_window("retail_net_wan", 10),
        "retail_net_20d_wan": sum_window("retail_net_wan", 20),
        "main_inflow_days_5d": main_inflow_days_5d,
        "main_streak": main_streak,
        "includes_today": includes_today,
        "as_of_date": effective[-1].get("date"),
    }


class StockDataService:
    """单只股票查询服务：支持双数据源切换、SQLite 缓存、自选股与 ETF 份额联动。"""

    def __init__(
        self,
        db_path: Path = STOCK_DB_PATH,
        etf_db_path: Path = ETF_DB_PATH,
        http_fetcher: HttpFetcher = http_get_bytes,
        quote_ttl: int = 8,
        kline_ttl: int = 60,
        fundflow_ttl: int = 20,
    ) -> None:
        self.db_path = Path(db_path)
        self.etf_db_path = Path(etf_db_path)
        self.http_fetcher = http_fetcher
        self.quote_ttl = quote_ttl
        self.kline_ttl = kline_ttl
        self.fundflow_ttl = fundflow_ttl
        self._lock = threading.RLock()
        self._us_secid_cache: dict[str, str] = {}
        self._init_db()

    def _remember_us_secid(self, symbol: str, secid: str) -> None:
        if symbol.startswith("us") and secid.startswith(("105.", "106.", "107.")):
            with self._lock:
                self._us_secid_cache[symbol] = secid

    def _candidate_secids(self, canonical: dict[str, str]) -> list[str]:
        if canonical["market"] != "us":
            return [canonical["secid"]]
        sym = canonical["symbol"]
        code = canonical["code"]
        with self._lock:
            cached_secid = self._us_secid_cache.get(sym)
        ordered = [cached_secid, canonical["secid"], f"105.{code}", f"106.{code}", f"107.{code}"]
        out: list[str] = []
        for s in ordered:
            if s and s not in out:
                out.append(s)
        return out

    def _connect(self) -> contextlib.AbstractContextManager[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        return contextlib.closing(sqlite3.connect(self.db_path, timeout=15))

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS quote_cache (
                    symbol TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS kline_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS fundflow_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS watchlist (
                    symbol TEXT PRIMARY KEY,
                    market TEXT NOT NULL,
                    code TEXT NOT NULL,
                    name TEXT NOT NULL,
                    added_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS search_history (
                    symbol TEXT PRIMARY KEY,
                    market TEXT NOT NULL,
                    code TEXT NOT NULL,
                    name TEXT NOT NULL,
                    queried_at TEXT NOT NULL
                );
                """
            )
            conn.commit()

    def _is_fresh(self, iso_ts: str, ttl_seconds: int) -> bool:
        if ttl_seconds <= 0:
            return False
        try:
            updated = dt.datetime.fromisoformat(iso_ts)
            return (dt.datetime.now() - updated).total_seconds() <= ttl_seconds
        except ValueError:
            return False

    def get_popular(self) -> list[dict[str, str]]:
        return [dict(item) for item in POPULAR_STOCKS]

    def _local_search_fallback(self, query: str, limit: int) -> list[dict[str, str]]:
        kw = query.strip().lower()
        candidates: list[dict[str, str]] = []
        seen: set[str] = set()

        with self._lock, self._connect() as conn:
            for table in ("watchlist", "search_history"):
                rows = conn.execute(
                    f"SELECT symbol, market, code, name FROM {table}"
                ).fetchall()
                for sym, mkt, code, name in rows:
                    if sym in seen:
                        continue
                    if not kw or kw in sym.lower() or kw in code.lower() or kw in name.lower():
                        canonical = normalize_symbol(sym)
                        candidates.append(
                            {
                                "symbol": sym,
                                "market": mkt,
                                "market_label": canonical["market_label"] if canonical else mkt,
                                "code": code,
                                "secid": canonical["secid"] if canonical else sym,
                                "name": name,
                                "pinyin": "",
                                "sec_type": "LOCAL",
                            }
                        )
                        seen.add(sym)

        for item in POPULAR_STOCKS:
            if item["symbol"] in seen:
                continue
            if (
                not kw
                or kw in item["symbol"].lower()
                or kw in item["code"].lower()
                or kw in item["name"].lower()
            ):
                canonical = normalize_symbol(item["symbol"])
                entry = dict(item)
                entry["secid"] = canonical["secid"] if canonical else item["symbol"]
                entry["pinyin"] = ""
                candidates.append(entry)
                seen.add(item["symbol"])

        return candidates[:limit]

    def search(self, query: str, limit: int = 10) -> list[dict[str, str]]:
        kw = query.strip()
        if not kw:
            return self.get_popular()[:limit]

        merged: list[dict[str, str]] = []
        seen: set[str] = set()

        def add_items(items: list[dict[str, str]]) -> None:
            for item in items:
                sym = item["symbol"]
                if sym not in seen:
                    seen.add(sym)
                    merged.append(item)
                    if item.get("market") == "us" and item.get("sec_type") != "LOCAL":
                        self._remember_us_secid(sym, item.get("secid", ""))

        # 1. 腾讯智能联想
        try:
            url = (
                f"{TENCENT_SMARTBOX_URL}?"
                + urllib.parse.urlencode({"v": "2", "t": "all", "c": "1", "q": kw})
            )
            raw = self.http_fetcher(
                url,
                {"User-Agent": USER_AGENT, "Referer": "https://gu.qq.com/"},
            )
            text = raw.decode("gbk", errors="replace")
            add_items(parse_tencent_smartbox(text))
        except Exception:
            pass

        # 2. 若不足，补东方财富搜索建议
        if len(merged) < limit:
            try:
                url = (
                    f"{EASTMONEY_SUGGEST_URL}?"
                    + urllib.parse.urlencode(
                        {
                            "input": kw,
                            "type": "14",
                            "token": EASTMONEY_SUGGEST_TOKEN,
                            "count": str(limit),
                        }
                    )
                )
                raw = self.http_fetcher(
                    url,
                    {"User-Agent": USER_AGENT, "Referer": "https://quote.eastmoney.com/"},
                )
                payload = json.loads(raw.decode("utf-8"))
                add_items(parse_eastmoney_suggest(payload))
            except Exception:
                pass

        # 3. 本地热门与历史兜底
        if len(merged) < limit:
            add_items(self._local_search_fallback(kw, limit))

        return merged[:limit]

    def resolve_symbol(self, raw: str) -> dict[str, str]:
        cleaned = (raw or "").strip()
        if not cleaned:
            raise ValueError("请输入股票代码或名称")
        canonical = normalize_symbol(cleaned)
        if canonical is not None:
            if canonical["market"] == "us":
                if re.fullmatch(r"(105|106|107)\..+", cleaned):
                    self._remember_us_secid(canonical["symbol"], canonical["secid"])
                else:
                    with self._lock:
                        cached_secid = self._us_secid_cache.get(canonical["symbol"])
                    if cached_secid:
                        canonical = dict(canonical)
                        canonical["secid"] = cached_secid
            return canonical

        matches = self.search(cleaned, limit=1)
        if not matches:
            raise ValueError(f"未找到匹配的股票: {cleaned}")
        top = matches[0]
        resolved = normalize_symbol(top.get("secid") or top["symbol"])
        if resolved is None:
            resolved = normalize_symbol(top["symbol"])
        if resolved is None:
            raise ValueError(f"无法识别的证券标识: {top['symbol']}")
        if resolved["market"] == "us":
            self._remember_us_secid(resolved["symbol"], resolved["secid"])
        return resolved

    def _query_etf_shares_summary(self, market: str, code: str) -> dict[str, Any] | None:
        """若本地存在 ETF 份额库且命中沪深 ETF 代码，附带份额动向摘要。"""
        if market not in ("sh", "sz") or not self.etf_db_path.exists():
            return None
        mkt_code = "1" if market == "sh" else "0"
        try:
            with contextlib.closing(sqlite3.connect(self.etf_db_path, timeout=5)) as conn:
                rows = conn.execute(
                    """
                    SELECT trade_date, shares, nav
                    FROM etf_shares
                    WHERE market = ? AND code = ?
                    ORDER BY trade_date DESC
                    LIMIT 25
                    """,
                    (mkt_code, code),
                ).fetchall()
        except sqlite3.Error:
            return None

        if not rows:
            return None
        latest_date, latest_shares, latest_nav = rows[0]
        prev_shares = rows[1][1] if len(rows) > 1 else None
        diff_1d_wan = (
            round((latest_shares - prev_shares) / 10000.0, 2)
            if prev_shares is not None
            else None
        )
        pct_1d = (
            round(((latest_shares - prev_shares) / prev_shares) * 100.0, 2)
            if (prev_shares is not None and prev_shares > 0)
            else None
        )
        # 计算连增/连减天数（rows 按日期降序）
        streak = 0
        if len(rows) >= 2:
            last_diff = rows[0][1] - rows[1][1]
            if abs(last_diff) > 1e-6:
                sign = 1 if last_diff > 0 else -1
                streak = 1
                for i in range(1, len(rows) - 1):
                    d = rows[i][1] - rows[i + 1][1]
                    if (sign > 0 and d > 1e-6) or (sign < 0 and d < -1e-6):
                        streak += 1
                    else:
                        break
                streak *= sign

        scale_yi = (
            round(latest_shares * latest_nav / 1e8, 4)
            if (latest_nav is not None and latest_nav > 0)
            else None
        )
        return {
            "latest_date": latest_date,
            "latest_shares_yi": round(latest_shares / 1e8, 3),
            "diff_1d_wan": diff_1d_wan,
            "pct_1d": pct_1d,
            "streak": streak,
            "nav": round(latest_nav, 4) if latest_nav is not None else None,
            "scale_yi": scale_yi,
        }

    def _record_history(self, symbol: str, market: str, code: str, name: str) -> None:
        now = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO search_history (symbol, market, code, name, queried_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    name = COALESCE(NULLIF(excluded.name, ''), search_history.name),
                    queried_at = excluded.queried_at
                """,
                (symbol, market, code, name, now),
            )
            conn.commit()

    def _is_in_watchlist(self, symbol: str) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM watchlist WHERE symbol = ?", (symbol,)
            ).fetchone()
            return row is not None

    def _fetch_tencent_quote(self, canonical: dict[str, str]) -> dict[str, Any] | None:
        url = TENCENT_QUOTE_URL.format(symbols=canonical["symbol"])
        raw = self.http_fetcher(
            url,
            {"User-Agent": USER_AGENT, "Referer": "https://gu.qq.com/"},
        )
        return parse_tencent_quote(raw.decode("gbk", errors="replace"), canonical)

    def _fetch_eastmoney_quote(self, canonical: dict[str, str]) -> dict[str, Any] | None:
        for secid in self._candidate_secids(canonical):
            params = urllib.parse.urlencode(
                {
                    "ut": EASTMONEY_UT,
                    "fltt": "2",
                    "invt": "2",
                    "secid": secid,
                    "fields": (
                        "f43,f44,f45,f46,f47,f48,f50,f51,f52,f57,f58,f60,"
                        "f116,f117,f127,f162,f167,f168,f169,f170,f171"
                    ),
                }
            )
            raw = self.http_fetcher(
                f"{EASTMONEY_QUOTE_URL}?{params}",
                {"User-Agent": USER_AGENT, "Referer": "https://quote.eastmoney.com/"},
            )
            cand = dict(canonical, secid=secid)
            parsed = parse_eastmoney_quote(json.loads(raw.decode("utf-8")), cand)
            if parsed is not None:
                self._remember_us_secid(canonical["symbol"], secid)
                canonical["secid"] = secid
                return parsed
        return None

    def get_quote(self, raw_symbol: str, force_refresh: bool = False) -> dict[str, Any]:
        canonical = self.resolve_symbol(raw_symbol)
        sym = canonical["symbol"]

        cached_payload: dict[str, Any] | None = None
        cached_at: str | None = None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, updated_at FROM quote_cache WHERE symbol = ?",
                (sym,),
            ).fetchone()
            if row:
                cached_payload = json.loads(row[0])
                cached_at = row[1]

        if not force_refresh and cached_payload and cached_at and self._is_fresh(cached_at, self.quote_ttl):
            result = dict(cached_payload)
            result["cached"] = True
            result["stale"] = False
            result["in_watchlist"] = self._is_in_watchlist(sym)
            result["etf_shares_summary"] = self._query_etf_shares_summary(canonical["market"], canonical["code"])
            return result

        quote: dict[str, Any] | None = None
        errors: list[str] = []
        for fetcher in (self._fetch_tencent_quote, self._fetch_eastmoney_quote):
            try:
                quote = fetcher(canonical)
                if quote is not None:
                    break
            except Exception as exc:
                errors.append(str(exc))

        if quote is not None:
            now = dt.datetime.now().isoformat(timespec="seconds")
            with self._lock, self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO quote_cache (symbol, payload_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(symbol) DO UPDATE SET
                        payload_json = excluded.payload_json,
                        updated_at = excluded.updated_at
                    """,
                    (sym, json.dumps(quote, ensure_ascii=False), now),
                )
                conn.commit()
            self._record_history(sym, canonical["market"], canonical["code"], quote["name"])
            quote["cached"] = False
            quote["stale"] = False
            quote["in_watchlist"] = self._is_in_watchlist(sym)
            quote["etf_shares_summary"] = self._query_etf_shares_summary(canonical["market"], canonical["code"])
            return quote

        if cached_payload is not None:
            result = dict(cached_payload)
            result["cached"] = True
            result["stale"] = True
            result["in_watchlist"] = self._is_in_watchlist(sym)
            result["etf_shares_summary"] = self._query_etf_shares_summary(canonical["market"], canonical["code"])
            self._record_history(sym, canonical["market"], canonical["code"], result.get("name", ""))
            return result

        if errors:
            raise RuntimeError(f"获取股票 {sym} 行情失败: {'; '.join(errors)}")
        raise LookupError(f"未查询到股票 {sym} 的行情数据")

    def _fetch_tencent_kline(
        self, canonical: dict[str, str], period: str, adjust: str, count: int
    ) -> list[dict[str, Any]]:
        adj_param = "" if adjust == "none" else adjust
        param_str = f"{canonical['symbol']},{period},,,{count},{adj_param}"
        url = f"{TENCENT_KLINE_URL}?{urllib.parse.urlencode({'param': param_str})}"
        raw = self.http_fetcher(
            url,
            {"User-Agent": USER_AGENT, "Referer": "https://gu.qq.com/"},
        )
        return parse_tencent_kline(raw.decode("utf-8", errors="replace"), canonical["symbol"])

    def _fetch_eastmoney_kline(
        self, canonical: dict[str, str], period: str, adjust: str, count: int
    ) -> list[dict[str, Any]]:
        klt_map = {"day": "101", "week": "102", "month": "103"}
        fqt_map = {"none": "0", "qfq": "1", "hfq": "2"}
        for secid in self._candidate_secids(canonical):
            params = urllib.parse.urlencode(
                {
                    "secid": secid,
                    "fields1": "f1,f2,f3,f4,f5,f6",
                    "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
                    "klt": klt_map[period],
                    "fqt": fqt_map[adjust],
                    "lmt": str(count),
                    "end": "20500101",
                    "ut": EASTMONEY_UT,
                }
            )
            raw = self.http_fetcher(
                f"{EASTMONEY_KLINE_URL}?{params}",
                {"User-Agent": USER_AGENT, "Referer": "https://quote.eastmoney.com/"},
            )
            bars = parse_eastmoney_kline(json.loads(raw.decode("utf-8")))
            if bars:
                self._remember_us_secid(canonical["symbol"], secid)
                canonical["secid"] = secid
                return bars
        return []

    def get_kline(
        self,
        raw_symbol: str,
        period: str = "day",
        adjust: str = "qfq",
        count: int = 250,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        if period not in VALID_PERIODS:
            raise ValueError(f"无效 period 参数: {period}")
        if adjust not in VALID_ADJUSTS:
            raise ValueError(f"无效 adjust 参数: {adjust}")
        if count < 10 or count > 1000:
            raise ValueError(f"count 必须在 10 到 1000 之间: {count}")

        canonical = self.resolve_symbol(raw_symbol)
        sym = canonical["symbol"]
        cache_key = f"{sym}:{period}:{adjust}:{count}"

        cached_payload: dict[str, Any] | None = None
        cached_at: str | None = None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, updated_at FROM kline_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
            if row:
                cached_payload = json.loads(row[0])
                cached_at = row[1]

        if not force_refresh and cached_payload and cached_at and self._is_fresh(cached_at, self.kline_ttl):
            res = dict(cached_payload)
            res["cached"] = True
            res["stale"] = False
            return res

        bars: list[dict[str, Any]] = []
        source = ""
        errors: list[str] = []

        for src_name, fetcher in (
            ("tencent", self._fetch_tencent_kline),
            ("eastmoney", self._fetch_eastmoney_kline),
        ):
            try:
                bars = fetcher(canonical, period, adjust, count)
                if bars:
                    source = src_name
                    break
            except Exception as exc:
                errors.append(str(exc))

        if bars:
            enriched = enrich_kline_series(bars)
            payload = {
                "symbol": sym,
                "market": canonical["market"],
                "market_label": canonical["market_label"],
                "code": canonical["code"],
                "period": period,
                "adjust": adjust,
                "source": source,
                "summary": enriched["summary"],
                "bars": enriched["bars"],
            }
            now = dt.datetime.now().isoformat(timespec="seconds")
            with self._lock, self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO kline_cache (cache_key, payload_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(cache_key) DO UPDATE SET
                        payload_json = excluded.payload_json,
                        updated_at = excluded.updated_at
                    """,
                    (cache_key, json.dumps(payload, ensure_ascii=False), now),
                )
                conn.commit()
            payload["cached"] = False
            payload["stale"] = False
            return payload

        if cached_payload is not None:
            res = dict(cached_payload)
            res["cached"] = True
            res["stale"] = True
            return res

        if errors:
            raise RuntimeError(f"获取 {sym} K 线失败: {'; '.join(errors)}")
        raise LookupError(f"未查询到 {sym} 的 K 线数据")

    def get_intraday(self, raw_symbol: str) -> dict[str, Any]:
        canonical = self.resolve_symbol(raw_symbol)
        sym = canonical["symbol"]
        errors: list[str] = []

        try:
            url = f"{TENCENT_MINUTE_URL}?{urllib.parse.urlencode({'code': sym})}"
            raw = self.http_fetcher(
                url,
                {"User-Agent": USER_AGENT, "Referer": "https://gu.qq.com/"},
            )
            parsed = parse_tencent_minute(json.loads(raw.decode("utf-8")), sym)
            if parsed["points"]:
                return parsed
        except Exception as exc:
            errors.append(str(exc))

        try:
            for secid in self._candidate_secids(canonical):
                params = urllib.parse.urlencode(
                    {
                        "secid": secid,
                        "fields1": "f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13",
                        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
                        "iscr": "0",
                        "ndays": "1",
                        "ut": EASTMONEY_UT,
                    }
                )
                raw = self.http_fetcher(
                    f"{EASTMONEY_TRENDS_URL}?{params}",
                    {"User-Agent": USER_AGENT, "Referer": "https://quote.eastmoney.com/"},
                )
                parsed = parse_eastmoney_trends(json.loads(raw.decode("utf-8")))
                parsed["symbol"] = sym
                if parsed["points"]:
                    self._remember_us_secid(sym, secid)
                    canonical["secid"] = secid
                    return parsed
        except Exception as exc:
            errors.append(str(exc))

        if errors:
            raise RuntimeError(f"获取 {sym} 分时数据失败: {'; '.join(errors)}")
        raise LookupError(f"暂无 {sym} 的分时数据")

    def _fetch_sina_realtime_fundflow(
        self, canonical: dict[str, str]
    ) -> dict[str, Any] | None:
        url = (
            f"{SINA_FUNDFLOW_RT_URL}?"
            + urllib.parse.urlencode({"daima": canonical["symbol"]})
        )
        raw = self.http_fetcher(
            url,
            {"User-Agent": USER_AGENT, "Referer": "https://finance.sina.com.cn/"},
        )
        return parse_sina_realtime_fundflow(json.loads(raw.decode("utf-8")))

    def _fetch_sina_history_fundflow(
        self, canonical: dict[str, str], days: int
    ) -> list[dict[str, Any]]:
        url = (
            f"{SINA_FUNDFLOW_HIST_URL}?"
            + urllib.parse.urlencode(
                {
                    "page": "1",
                    "num": str(days),
                    "sort": "opendate",
                    "asc": "0",
                    "daima": canonical["symbol"],
                }
            )
        )
        raw = self.http_fetcher(
            url,
            {"User-Agent": USER_AGENT, "Referer": "https://finance.sina.com.cn/"},
        )
        return parse_sina_history_fundflow(json.loads(raw.decode("utf-8")))

    def _fetch_eastmoney_realtime_fundflow(
        self, canonical: dict[str, str]
    ) -> dict[str, Any] | None:
        for secid in self._candidate_secids(canonical):
            params = urllib.parse.urlencode(
                {
                    "ut": EASTMONEY_UT,
                    "fltt": "2",
                    "invt": "2",
                    "secid": secid,
                    "fields": (
                        "f48,f57,f58,f135,f136,f137,f138,f139,f140,"
                        "f141,f142,f143,f144,f145,f146,f147,f148,f149,"
                        "f193,f194,f195,f196,f197"
                    ),
                }
            )
            raw = self.http_fetcher(
                f"{EASTMONEY_QUOTE_URL}?{params}",
                {
                    "User-Agent": USER_AGENT,
                    "Referer": "https://quote.eastmoney.com/",
                    "Connection": "close",
                },
            )
            parsed = parse_eastmoney_realtime_fundflow(json.loads(raw.decode("utf-8")))
            if parsed is not None:
                self._remember_us_secid(canonical["symbol"], secid)
                canonical["secid"] = secid
                return parsed
        return None

    def _fetch_eastmoney_history_fundflow(
        self, canonical: dict[str, str], days: int
    ) -> list[dict[str, Any]]:
        for secid in self._candidate_secids(canonical):
            params = urllib.parse.urlencode(
                {
                    "lmt": str(days),
                    "klt": "101",
                    "secid": secid,
                    "fields1": "f1,f2,f3,f7",
                    "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63",
                    "ut": EASTMONEY_UT,
                }
            )
            raw = self.http_fetcher(
                f"{EASTMONEY_FFLOW_DAY_URL}?{params}",
                {
                    "User-Agent": USER_AGENT,
                    "Referer": "https://data.eastmoney.com/",
                    "Connection": "close",
                },
            )
            rows = parse_eastmoney_history_fundflow(json.loads(raw.decode("utf-8")))
            if rows:
                self._remember_us_secid(canonical["symbol"], secid)
                canonical["secid"] = secid
                return rows
        return []

    def _read_cached_quote_meta(self, symbol: str) -> tuple[float | None, str | None]:
        """从本地 quote_cache 读取最近成交额与行情日期，减少重复网络请求。"""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM quote_cache WHERE symbol = ?",
                (symbol,),
            ).fetchone()
        if not row:
            return None, None
        try:
            cached_q = json.loads(row[0])
        except ValueError:
            return None, None
        amt = _to_float(cached_q.get("amount_wan"))
        ts = str(cached_q.get("timestamp") or "").strip()
        date_str = ts[:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", ts[:10]) else None
        return amt, date_str

    def _fetch_tencent_pk_fundflow(
        self, canonical: dict[str, str]
    ) -> dict[str, Any] | None:
        amount_wan, _ = self._read_cached_quote_meta(canonical["symbol"])
        if amount_wan is None:
            try:
                q = self._fetch_tencent_quote(canonical)
                if q:
                    amount_wan = _to_float(q.get("amount_wan"))
            except Exception:
                amount_wan = None

        url = TENCENT_PK_URL.format(symbol=canonical["symbol"])
        raw = self.http_fetcher(
            url,
            {"User-Agent": USER_AGENT, "Referer": "https://gu.qq.com/"},
        )
        return parse_tencent_pk_fundflow(
            raw.decode("gbk", errors="replace"),
            amount_wan=amount_wan,
        )

    def _synthesize_today_from_history(
        self, last_row: dict[str, Any], hist_source: str
    ) -> dict[str, Any]:
        """当实时资金流接口暂不可用时，基于最近交易日历史记录构造当日摘要。"""
        def opt_wan_to_yuan(key: str) -> float | None:
            v = last_row.get(key)
            return float(v) * 10000.0 if v is not None else None

        total_wan = last_row.get("total_amount_wan")
        total_yuan = float(total_wan) * 10000.0 if total_wan is not None else None
        tiers = {
            "super_large": _build_tier_entry(
                "超大单", None, None, opt_wan_to_yuan("super_large_net_wan"), total_yuan
            ),
            "large": _build_tier_entry(
                "大单", None, None, opt_wan_to_yuan("large_net_wan"), total_yuan
            ),
            "medium": _build_tier_entry(
                "中单", None, None, opt_wan_to_yuan("medium_net_wan"), total_yuan
            ),
            "small": _build_tier_entry(
                "小单", None, None, opt_wan_to_yuan("small_net_wan"), total_yuan
            ),
        }
        src_tag = f"{hist_source}_history" if hist_source else "history"
        methodology = (
            "东方财富最近交易日资金流向汇总"
            if hist_source == "eastmoney"
            else "最近交易日资金流向汇总"
        )
        return {
            "date": last_row.get("date"),
            "total_amount_wan": total_wan,
            "main": _build_actor_summary(
                opt_wan_to_yuan("main_buy_wan"),
                opt_wan_to_yuan("main_sell_wan"),
                opt_wan_to_yuan("main_net_wan"),
                total_yuan,
                net_pct_override=last_row.get("main_net_pct"),
            ),
            "retail": _build_actor_summary(
                opt_wan_to_yuan("retail_buy_wan"),
                opt_wan_to_yuan("retail_sell_wan"),
                opt_wan_to_yuan("retail_net_wan"),
                total_yuan,
                net_pct_override=last_row.get("retail_net_pct"),
            ),
            "tiers": tiers,
            "pk_ratios": None,
            "source": src_tag,
            "methodology": methodology,
        }

    def get_fund_flow(
        self,
        raw_symbol: str,
        days: int = 30,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """获取单只股票主力/散户买卖及多日资金流向（支持多源自动切换与缓存兜底）。"""
        if days < 5 or days > 120:
            raise ValueError(f"days 必须在 5 到 120 之间: {days}")

        canonical = self.resolve_symbol(raw_symbol)
        sym = canonical["symbol"]
        mkt = canonical["market"]
        cache_key = f"{sym}:{days}"

        cached_payload: dict[str, Any] | None = None
        cached_at: str | None = None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, updated_at FROM fundflow_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
            if row:
                cached_payload = json.loads(row[0])
                cached_at = row[1]

        if (
            not force_refresh
            and cached_payload
            and cached_at
            and self._is_fresh(cached_at, self.fundflow_ttl)
        ):
            res = dict(cached_payload)
            res["cached"] = True
            res["stale"] = False
            return res

        errors: list[str] = []
        today: dict[str, Any] | None = None
        if mkt in ("sh", "sz"):
            rt_fetchers = (
                self._fetch_sina_realtime_fundflow,
                self._fetch_eastmoney_realtime_fundflow,
                self._fetch_tencent_pk_fundflow,
            )
        else:
            rt_fetchers = (self._fetch_eastmoney_realtime_fundflow,)

        for fetcher in rt_fetchers:
            try:
                candidate = fetcher(canonical)
                if candidate is not None:
                    today = candidate
                    break
            except Exception as exc:
                errors.append(str(exc))

        history: list[dict[str, Any]] = []
        hist_source = ""
        if mkt in ("sh", "sz"):
            hist_fetchers = (
                ("sina", self._fetch_sina_history_fundflow),
                ("eastmoney", self._fetch_eastmoney_history_fundflow),
            )
        else:
            hist_fetchers = (("eastmoney", self._fetch_eastmoney_history_fundflow),)

        for src_name, hist_fetcher in hist_fetchers:
            try:
                rows = hist_fetcher(canonical, days)
                if rows:
                    history = rows
                    hist_source = src_name
                    break
            except Exception as exc:
                errors.append(str(exc))

        if today is None and history:
            today = self._synthesize_today_from_history(history[-1], hist_source)

        if today is not None and not today.get("date"):
            _, quote_date = self._read_cached_quote_meta(sym)
            today["date"] = quote_date or dt.date.today().isoformat()

        if today is not None or history:
            sources: list[str] = []
            if today and today.get("source"):
                sources.append(str(today["source"]))
            if hist_source and hist_source not in sources:
                sources.append(hist_source)
            source_str = "+".join(sources)
            methodology = (
                today["methodology"]
                if today and today.get("methodology")
                else (
                    "东方财富历史资金流向口径"
                    if hist_source == "eastmoney"
                    else "新浪历史资金流向口径"
                )
            )
            now = dt.datetime.now().isoformat(timespec="seconds")
            payload = {
                "symbol": sym,
                "market": mkt,
                "market_label": canonical["market_label"],
                "code": canonical["code"],
                "available": True,
                "reason": None,
                "source": source_str,
                "methodology": methodology,
                "today": today,
                "history": history,
                "summary": summarize_fundflow_history(history, today=today),
                "updated_at": now,
            }
            with self._lock, self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO fundflow_cache (cache_key, payload_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(cache_key) DO UPDATE SET
                        payload_json = excluded.payload_json,
                        updated_at = excluded.updated_at
                    """,
                    (cache_key, json.dumps(payload, ensure_ascii=False), now),
                )
                conn.commit()
            payload["cached"] = False
            payload["stale"] = False
            return payload

        if cached_payload is not None:
            res = dict(cached_payload)
            res["cached"] = True
            res["stale"] = True
            return res

        reason = "暂未获取到该标的的主力/散户资金流向数据"
        if errors:
            reason = f"{reason}（{'; '.join(errors[:2])}）"
        return {
            "symbol": sym,
            "market": mkt,
            "market_label": canonical["market_label"],
            "code": canonical["code"],
            "available": False,
            "reason": reason,
            "source": "",
            "methodology": "",
            "today": None,
            "history": [],
            "summary": summarize_fundflow_history([]),
            "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
            "cached": False,
            "stale": False,
        }

    def list_watchlist(self, with_quotes: bool = False) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT symbol, market, code, name, added_at
                FROM watchlist
                ORDER BY added_at DESC
                """
            ).fetchall()

        items: list[dict[str, Any]] = []
        for sym, mkt, code, name, added_at in rows:
            canonical = normalize_symbol(sym)
            items.append(
                {
                    "symbol": sym,
                    "market": mkt,
                    "market_label": canonical["market_label"] if canonical else mkt,
                    "code": code,
                    "name": name,
                    "added_at": added_at,
                    "price": None,
                    "pct_change": None,
                    "change": None,
                }
            )

        if with_quotes and items:
            try:
                joined = ",".join(item["symbol"] for item in items)
                url = TENCENT_QUOTE_URL.format(symbols=joined)
                raw = self.http_fetcher(
                    url,
                    {"User-Agent": USER_AGENT, "Referer": "https://gu.qq.com/"},
                )
                text = raw.decode("gbk", errors="replace")
                for item in items:
                    canonical = normalize_symbol(item["symbol"])
                    if not canonical:
                        continue
                    q = parse_tencent_quote(text, canonical, allow_fallback=False)
                    if q:
                        item["name"] = q["name"] or item["name"]
                        item["price"] = q["price"]
                        item["pct_change"] = q["pct_change"]
                        item["change"] = q["change"]
            except Exception:
                pass

            missing_syms = [item["symbol"] for item in items if item["price"] is None]
            if missing_syms:
                placeholders = ",".join("?" for _ in missing_syms)
                with self._lock, self._connect() as conn:
                    rows = conn.execute(
                        f"SELECT symbol, payload_json FROM quote_cache WHERE symbol IN ({placeholders})",
                        tuple(missing_syms),
                    ).fetchall()
                cache_map: dict[str, dict[str, Any]] = {}
                for sym_key, raw_json in rows:
                    try:
                        cache_map[sym_key] = json.loads(raw_json)
                    except ValueError:
                        continue
                for item in items:
                    if item["price"] is None and item["symbol"] in cache_map:
                        q = cache_map[item["symbol"]]
                        item["name"] = q.get("name") or item["name"]
                        item["price"] = q.get("price")
                        item["pct_change"] = q.get("pct_change")
                        item["change"] = q.get("change")

        return items

    def add_watchlist(self, raw_symbol: str, name: str | None = None) -> dict[str, str]:
        canonical = self.resolve_symbol(raw_symbol)
        sym = canonical["symbol"]
        resolved_name = (name or "").strip()
        if not resolved_name:
            try:
                quote = self.get_quote(sym)
                resolved_name = quote.get("name") or canonical["code"]
            except Exception:
                matches = self._local_search_fallback(canonical["code"], 1)
                resolved_name = matches[0]["name"] if matches else canonical["code"]

        now = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO watchlist (symbol, market, code, name, added_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    name = COALESCE(NULLIF(excluded.name, ''), watchlist.name)
                """,
                (sym, canonical["market"], canonical["code"], resolved_name, now),
            )
            conn.commit()
        return {
            "symbol": sym,
            "market": canonical["market"],
            "market_label": canonical["market_label"],
            "code": canonical["code"],
            "name": resolved_name,
            "added_at": now,
        }

    def remove_watchlist(self, raw_symbol: str) -> bool:
        canonical = normalize_symbol(raw_symbol)
        sym = canonical["symbol"] if canonical else raw_symbol.strip()
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM watchlist WHERE symbol = ?", (sym,))
            conn.commit()
            return cur.rowcount > 0

    def list_history(self, limit: int = 12) -> list[dict[str, str]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT symbol, market, code, name, queried_at
                FROM search_history
                ORDER BY queried_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        out: list[dict[str, str]] = []
        for sym, mkt, code, name, queried_at in rows:
            canonical = normalize_symbol(sym)
            out.append(
                {
                    "symbol": sym,
                    "market": mkt,
                    "market_label": canonical["market_label"] if canonical else mkt,
                    "code": code,
                    "name": name,
                    "queried_at": queried_at,
                }
            )
        return out

    def clear_history(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM search_history")
            conn.commit()

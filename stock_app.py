"""单只股票查询本地 Web 应用与命令行查询入口（纯 Python 标准库）。"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import stock_data as sd

BASE_DIR = Path(__file__).resolve().parent
STOCK_WEB_DIR = BASE_DIR / "frontend" / "dist" / "stock"

STATIC_ROUTES: dict[str, tuple[Path, str]] = {
    "/": (STOCK_WEB_DIR / "index.html", "text/html; charset=utf-8"),
    "/index.html": (STOCK_WEB_DIR / "index.html", "text/html; charset=utf-8"),
    "/styles.css": (STOCK_WEB_DIR / "styles.css", "text/css; charset=utf-8"),
    "/app.js": (STOCK_WEB_DIR / "app.js", "application/javascript; charset=utf-8"),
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
    assets_root = (STOCK_WEB_DIR / "assets").resolve()
    try:
        candidate = (assets_root / rel).resolve()
    except OSError:
        return None
    if not candidate.is_relative_to(assets_root) or not candidate.is_file():
        return None
    ctype = ASSET_CONTENT_TYPES.get(candidate.suffix.lower(), "application/octet-stream")
    return candidate, ctype


class StockHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        service: sd.StockDataService,
    ) -> None:
        self.service = service
        super().__init__(server_address, handler_cls)


class StockHandler(BaseHTTPRequestHandler):
    """单只股票查询 HTTP 路由处理器，静态资源严格白名单限制。"""

    server: StockHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        logging.getLogger("stock_app").debug(format, *args)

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

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("请求体必须为 JSON 对象")
        return data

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
            if path == "/api/popular":
                self._send_json(HTTPStatus.OK, {"items": self.server.service.get_popular()})
                return

            if path == "/api/search":
                try:
                    limit = int(param("limit", "10"))
                except ValueError as exc:
                    raise ValueError("limit 必须为整数") from exc
                limit = max(1, min(50, limit))
                items = self.server.service.search(param("q", ""), limit=limit)
                self._send_json(HTTPStatus.OK, {"items": items})
                return

            if path == "/api/stock/quote":
                symbol = param("symbol")
                refresh = param("refresh", "0") in ("1", "true", "True")
                quote = self.server.service.get_quote(symbol, force_refresh=refresh)
                self._send_json(HTTPStatus.OK, quote)
                return

            if path == "/api/stock/kline":
                symbol = param("symbol")
                period = param("period", "day").lower()
                adjust = param("adjust", "qfq").lower()
                try:
                    count = int(param("count", "250"))
                except ValueError as exc:
                    raise ValueError("count 必须为整数") from exc
                refresh = param("refresh", "0") in ("1", "true", "True")
                res = self.server.service.get_kline(
                    symbol,
                    period=period,
                    adjust=adjust,
                    count=count,
                    force_refresh=refresh,
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/stock/intraday":
                symbol = param("symbol")
                res = self.server.service.get_intraday(symbol)
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/stock/fundflow":
                symbol = param("symbol")
                try:
                    days = int(param("days", "30"))
                except ValueError as exc:
                    raise ValueError("days 必须为整数") from exc
                refresh = param("refresh", "0") in ("1", "true", "True")
                res = self.server.service.get_fund_flow(
                    symbol, days=days, force_refresh=refresh
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/watchlist":
                with_quotes = param("quotes", "0") in ("1", "true", "True")
                items = self.server.service.list_watchlist(with_quotes=with_quotes)
                self._send_json(HTTPStatus.OK, {"items": items})
                return

            if path == "/api/history":
                try:
                    limit = int(param("limit", "12"))
                except ValueError as exc:
                    raise ValueError("limit 必须为整数") from exc
                limit = max(1, min(50, limit))
                items = self.server.service.list_history(limit=limit)
                self._send_json(HTTPStatus.OK, {"items": items})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"未知路径: {path}"})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except LookupError as exc:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
        except RuntimeError as exc:
            self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
        except Exception as exc:
            logging.getLogger("stock_app").exception("处理请求出错 %s: %s", self.path, exc)
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/watchlist":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"未知路径: {parsed.path}"})
            return

        try:
            body = self._read_json_body()
            symbol = str(body.get("symbol") or "").strip()
            if not symbol:
                raise ValueError("symbol 不能为空")
            name = str(body.get("name") or "").strip() or None
            item = self.server.service.add_watchlist(symbol, name=name)
            self._send_json(HTTPStatus.CREATED, item)
        except json.JSONDecodeError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "无效的 JSON 请求体"})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)

        try:
            if parsed.path == "/api/watchlist":
                symbol = (qs.get("symbol") or [""])[0].strip()
                if not symbol:
                    raise ValueError("缺少 symbol 参数")
                deleted = self.server.service.remove_watchlist(symbol)
                self._send_json(HTTPStatus.OK, {"deleted": deleted, "symbol": symbol})
                return

            if parsed.path == "/api/history":
                self.server.service.clear_history()
                self._send_json(HTTPStatus.OK, {"cleared": True})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"未知路径: {parsed.path}"})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})


def create_server(
    host: str = "127.0.0.1",
    port: int = 8766,
    db_path: Path = sd.STOCK_DB_PATH,
    etf_db_path: Path = sd.ETF_DB_PATH,
    service: sd.StockDataService | None = None,
) -> StockHTTPServer:
    """创建单只股票查询 HTTP 服务。"""
    svc = service or sd.StockDataService(db_path=db_path, etf_db_path=etf_db_path)
    return StockHTTPServer((host, port), StockHandler, svc)


def _fmt_opt(val: float | None, digits: int = 2, suffix: str = "", signed: bool = False) -> str:
    if val is None:
        return "--"
    if signed and val > 0:
        return f"+{val:.{digits}f}{suffix}"
    return f"{val:.{digits}f}{suffix}"


def _fmt_wan_cli(val: float | None, signed: bool = False) -> str:
    if val is None:
        return "--"
    if abs(val) >= 10000.0:
        return _fmt_opt(val / 10000.0, 2, " 亿", signed=signed)
    return _fmt_opt(val, 2, " 万", signed=signed)


def _fmt_actor_cli(label: str, actor: dict[str, Any] | None) -> str:
    if not actor:
        return f"{label}: --"
    buy_s = _fmt_wan_cli(actor.get("buy_wan"))
    sell_s = _fmt_wan_cli(actor.get("sell_wan"))
    net_s = _fmt_wan_cli(actor.get("net_wan"), signed=True)
    pct_s = _fmt_opt(actor.get("net_pct"), 2, "%", signed=True)
    return f"{label}: 买 {buy_s} / 卖 {sell_s} / 净 {net_s} (占比 {pct_s})"


def format_cli_quote(
    quote: dict[str, Any], fund_flow: dict[str, Any] | None = None
) -> str:
    """格式化单只股票终端查询摘要。"""
    lines = [
        f"[{quote.get('market_label', '')}] {quote.get('name', '')} ({quote.get('code', '')}) · {quote.get('symbol', '')}",
        (
            f"最新价: {_fmt_opt(quote.get('price'), 2)} {quote.get('currency', '')}  "
            f"涨跌: {_fmt_opt(quote.get('change'), 2, signed=True)} "
            f"({_fmt_opt(quote.get('pct_change'), 2, '%', signed=True)})"
        ),
        (
            f"今开: {_fmt_opt(quote.get('open'))} | 昨收: {_fmt_opt(quote.get('prev_close'))} | "
            f"最高: {_fmt_opt(quote.get('high'))} | 最低: {_fmt_opt(quote.get('low'))}"
        ),
        (
            f"成交量: {_fmt_opt(quote.get('volume'), 0)} {quote.get('volume_unit', '')} | "
            f"成交额: {_fmt_opt(quote.get('amount_wan'), 2, ' 万')} | "
            f"换手率: {_fmt_opt(quote.get('turnover_rate'), 2, '%')} | "
            f"振幅: {_fmt_opt(quote.get('amplitude'), 2, '%')}"
        ),
        (
            f"PE(TTM): {_fmt_opt(quote.get('pe_ttm'))} | PB: {_fmt_opt(quote.get('pb'))} | "
            f"总市值: {_fmt_opt(quote.get('total_mv_yi'), 2, ' 亿')} | "
            f"流通市值: {_fmt_opt(quote.get('circ_mv_yi'), 2, ' 亿')}"
        ),
    ]
    asks = quote.get("asks") or []
    bids = quote.get("bids") or []
    if asks or bids:
        top_ask = f"卖一 {_fmt_opt(asks[0]['price'])} ({asks[0]['volume']:.0f})" if asks else "卖一 --"
        top_bid = f"买一 {_fmt_opt(bids[0]['price'])} ({bids[0]['volume']:.0f})" if bids else "买一 --"
        lines.append(f"盘口: {top_bid} | {top_ask}")

    etf_info = quote.get("etf_shares_summary")
    if etf_info:
        lines.append(
            f"本地ETF份额({etf_info['latest_date']}): {etf_info['latest_shares_yi']:.3f}亿份 | "
            f"日变动: {_fmt_opt(etf_info.get('diff_1d_wan'), 2, '万份', signed=True)} | "
            f"连增/减: {etf_info.get('streak', 0)}日"
        )

    if fund_flow and fund_flow.get("available") and fund_flow.get("today"):
        today_ff = fund_flow["today"]
        lines.append(_fmt_actor_cli("主力买卖", today_ff.get("main")))
        lines.append(_fmt_actor_cli("散户买卖", today_ff.get("retail")))

    lines.append(f"时间: {quote.get('timestamp', '--')} | 数据源: {quote.get('source', '--')}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="个股行情实时查询终端（Web 应用 + 命令行）")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8766, help="监听端口（默认 8766）")
    parser.add_argument("--db", default=str(sd.STOCK_DB_PATH), help="SQLite 缓存数据库路径")
    parser.add_argument("--open", action="store_true", help="启动后自动打开默认浏览器")
    parser.add_argument("--query", help="直接查询单只股票代码或名称并输出结果后退出")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    args = build_parser().parse_args(argv)
    db_path = Path(args.db)

    if args.query:
        service = sd.StockDataService(db_path=db_path)
        try:
            quote = service.get_quote(args.query)
            try:
                fund_flow = service.get_fund_flow(quote["symbol"], days=10)
            except Exception:
                fund_flow = None
            print(format_cli_quote(quote, fund_flow=fund_flow))
            return 0
        except Exception as exc:
            print(f"查询失败: {exc}", file=sys.stderr)
            return 1

    server = create_server(host=args.host, port=args.port, db_path=db_path)
    url = f"http://{args.host}:{server.server_port}/"
    print(f"个股查询本地 Web 应用已启动: {url}")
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

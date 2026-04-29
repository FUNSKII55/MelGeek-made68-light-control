"""Drive MADE68 lights from Binance USD-M Futures testnet PnL.

This script is read-only: it only calls Binance account/market data endpoints
and never submits, modifies, or cancels orders.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import os
import sys
import time
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlencode

import requests

from made68_light import (
    BACKLIGHT_BRIGHTNESS_DEFAULT,
    BOX_VALUE_MAX,
    PANEL,
    PANEL_PRE,
    LightDevice,
    Made68LightError,
    make_backlight_brightness_packet,
    make_box_hsv_packet,
)


TESTNET_BASE_URL = "https://testnet.binancefuture.com"
MAINNET_BASE_URL = "https://fapi.binance.com"
DEFAULT_INTERVAL = 2.0
DEFAULT_MAX_PNL = Decimal("10")
DEFAULT_MIN_BACKLIGHT = 6
DEFAULT_MAX_BACKLIGHT = BACKLIGHT_BRIGHTNESS_DEFAULT
DEFAULT_MIN_BOX_VALUE = 12
DEFAULT_MAX_BOX_VALUE = BOX_VALUE_MAX

GREEN_HUE = 0x55
RED_HUE = 0x00
WHITE_HUE = 0x00


class BinanceLightError(RuntimeError):
    """Raised when Binance data cannot be fetched or interpreted."""


@dataclass(frozen=True)
class LightLevels:
    color: str
    pnl: Decimal
    ratio: Decimal
    backlight_brightness: int
    box_hue: int
    box_saturation: int
    box_value: int


class BinanceUsdMFuturesClient:
    def __init__(
        self,
        *,
        api_key: str,
        api_secret: str,
        base_url: str = TESTNET_BASE_URL,
        timeout: float = 8.0,
        recv_window: int = 5000,
    ) -> None:
        self.api_key = api_key
        self.api_secret = api_secret
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.recv_window = recv_window

    def _signed_get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        query_params: dict[str, Any] = dict(params or {})
        query_params["recvWindow"] = self.recv_window
        query_params["timestamp"] = int(time.time() * 1000)
        query = urlencode(query_params)
        signature = hmac.new(self.api_secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()
        url = f"{self.base_url}{path}?{query}&signature={signature}"
        response = requests.get(
            url,
            headers={"X-MBX-APIKEY": self.api_key},
            timeout=self.timeout,
        )
        return self._parse_response(response)

    def _public_get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        response = requests.get(f"{self.base_url}{path}", params=params or {}, timeout=self.timeout)
        return self._parse_response(response)

    @staticmethod
    def _parse_response(response: requests.Response) -> Any:
        try:
            data = response.json()
        except ValueError as exc:
            raise BinanceLightError(f"Binance returned non-JSON response: HTTP {response.status_code}") from exc
        if response.status_code >= 400:
            msg = data.get("msg") if isinstance(data, dict) else data
            code = data.get("code") if isinstance(data, dict) else response.status_code
            raise BinanceLightError(f"Binance API error {code}: {msg}")
        return data

    def position_risk(self, symbol: str) -> list[dict[str, Any]]:
        data = self._signed_get("/fapi/v3/positionRisk", {"symbol": symbol.upper()})
        if not isinstance(data, list):
            raise BinanceLightError(f"Unexpected positionRisk response: {data!r}")
        return data

    def user_trades(self, symbol: str, order_id: int | None = None, limit: int = 100) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"symbol": symbol.upper(), "limit": limit}
        if order_id is not None:
            params["orderId"] = order_id
        data = self._signed_get("/fapi/v1/userTrades", params)
        if not isinstance(data, list):
            raise BinanceLightError(f"Unexpected userTrades response: {data!r}")
        return data

    def mark_price(self, symbol: str) -> Decimal:
        data = self._public_get("/fapi/v1/premiumIndex", {"symbol": symbol.upper()})
        if not isinstance(data, dict) or "markPrice" not in data:
            raise BinanceLightError(f"Unexpected premiumIndex response: {data!r}")
        return _decimal(data["markPrice"], "markPrice")


def _decimal(value: Any, name: str) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise BinanceLightError(f"Invalid {name}: {value!r}") from exc


def _load_credentials(testnet: bool) -> tuple[str, str]:
    if testnet:
        api_key = os.environ.get("BINANCE_FUTURES_TESTNET_API_KEY") or os.environ.get("BINANCE_API_KEY")
        api_secret = os.environ.get("BINANCE_FUTURES_TESTNET_API_SECRET") or os.environ.get("BINANCE_API_SECRET")
        label = "BINANCE_FUTURES_TESTNET_API_KEY / BINANCE_FUTURES_TESTNET_API_SECRET"
    else:
        api_key = os.environ.get("BINANCE_FUTURES_API_KEY") or os.environ.get("BINANCE_API_KEY")
        api_secret = os.environ.get("BINANCE_FUTURES_API_SECRET") or os.environ.get("BINANCE_API_SECRET")
        label = "BINANCE_FUTURES_API_KEY / BINANCE_FUTURES_API_SECRET"
    if not api_key or not api_secret:
        raise BinanceLightError(f"Missing Binance credentials. Set {label} in environment variables.")
    return api_key, api_secret


def _choose_position(positions: list[dict[str, Any]], position_side: str) -> dict[str, Any] | None:
    wanted = position_side.upper()
    non_zero: list[dict[str, Any]] = []
    for position in positions:
        amt = _decimal(position.get("positionAmt", "0"), "positionAmt")
        if amt == 0:
            continue
        if wanted != "AUTO" and str(position.get("positionSide", "")).upper() != wanted:
            continue
        non_zero.append(position)
    if not non_zero:
        return None
    if wanted == "AUTO" and len(non_zero) > 1:
        sides = ", ".join(str(item.get("positionSide", "UNKNOWN")) for item in non_zero)
        raise BinanceLightError(f"Multiple open position sides found ({sides}). Use --position-side LONG/SHORT/BOTH.")
    return non_zero[0]


def get_position_pnl(client: BinanceUsdMFuturesClient, symbol: str, position_side: str = "AUTO") -> Decimal:
    positions = client.position_risk(symbol)
    position = _choose_position(positions, position_side)
    if position is None:
        return Decimal("0")
    return _decimal(position.get("unRealizedProfit", "0"), "unRealizedProfit")


def get_trade_pnl(
    client: BinanceUsdMFuturesClient,
    symbol: str,
    order_id: int,
    leg_side: str = "AUTO",
) -> Decimal:
    trades = client.user_trades(symbol, order_id=order_id)
    if not trades:
        raise BinanceLightError(f"No trades found for {symbol.upper()} orderId={order_id}")

    first_side = str(trades[0].get("side", "")).upper()
    first_position_side = str(trades[0].get("positionSide", "")).upper()
    side = leg_side.upper()
    if side == "AUTO":
        if first_position_side in ("LONG", "SHORT"):
            side = first_position_side
        elif first_side == "BUY":
            side = "LONG"
        elif first_side == "SELL":
            side = "SHORT"
        else:
            raise BinanceLightError(f"Cannot infer trade side from: {trades[0]!r}")
    if side not in ("LONG", "SHORT"):
        raise BinanceLightError("--leg-side must be auto, long, or short")

    total_qty = Decimal("0")
    total_cost = Decimal("0")
    for trade in trades:
        qty = _decimal(trade.get("qty", "0"), "qty")
        price = _decimal(trade.get("price", "0"), "price")
        total_qty += qty
        total_cost += qty * price
    if total_qty <= 0:
        return Decimal("0")

    entry_price = total_cost / total_qty
    mark_price = client.mark_price(symbol)
    if side == "LONG":
        return (mark_price - entry_price) * total_qty
    return (entry_price - mark_price) * total_qty


def pnl_to_light_levels(
    pnl: Decimal,
    *,
    max_pnl: Decimal,
    min_backlight: int,
    max_backlight: int,
    min_box_value: int,
    max_box_value: int,
) -> LightLevels:
    max_pnl = max(Decimal("0.00000001"), abs(max_pnl))
    ratio = min(Decimal("1"), abs(pnl) / max_pnl)

    if pnl > 0:
        color = "green"
        hue = GREEN_HUE
        saturation = 255
    elif pnl < 0:
        color = "red"
        hue = RED_HUE
        saturation = 255
    else:
        color = "white"
        hue = WHITE_HUE
        saturation = 0

    backlight = _lerp_int(min_backlight, max_backlight, ratio)
    box_value = _lerp_int(min_box_value, max_box_value, ratio)
    return LightLevels(color, pnl, ratio, backlight, hue, saturation, box_value)


def _lerp_int(low: int, high: int, ratio: Decimal) -> int:
    low, high = int(low), int(high)
    if high < low:
        low, high = high, low
    value = Decimal(low) + (Decimal(high - low) * ratio)
    return max(low, min(high, int(value.to_integral_value())))


def apply_levels(levels: LightLevels, *, dry_run: bool = False) -> None:
    if dry_run:
        return
    with LightDevice() as controller:
        controller.write_packet(make_backlight_brightness_packet(levels.backlight_brightness))
        controller.write_packet(PANEL_PRE)
        time.sleep(0.025)
        controller.write_packet(PANEL[levels.color])
        controller.write_packet(make_box_hsv_packet(levels.box_hue, levels.box_saturation, levels.box_value))


def print_levels(prefix: str, levels: LightLevels) -> None:
    print(
        f"{prefix} pnl={levels.pnl:+.6f}USDT color={levels.color} "
        f"backlight={levels.backlight_brightness} box_value={levels.box_value} ratio={levels.ratio:.2%}",
        flush=True,
    )


def build_client(args: argparse.Namespace) -> BinanceUsdMFuturesClient:
    api_key, api_secret = _load_credentials(testnet=not args.mainnet)
    base_url = args.base_url or (MAINNET_BASE_URL if args.mainnet else TESTNET_BASE_URL)
    return BinanceUsdMFuturesClient(
        api_key=api_key,
        api_secret=api_secret,
        base_url=base_url,
        timeout=args.timeout,
        recv_window=args.recv_window,
    )


def monitor_position(args: argparse.Namespace) -> None:
    client = build_client(args)
    while True:
        pnl = get_position_pnl(client, args.symbol, args.position_side)
        levels = pnl_to_light_levels(
            pnl,
            max_pnl=Decimal(str(args.max_pnl)),
            min_backlight=args.min_backlight,
            max_backlight=args.max_backlight,
            min_box_value=args.min_box_value,
            max_box_value=args.max_box_value,
        )
        print_levels(args.symbol.upper(), levels)
        apply_levels(levels, dry_run=args.dry_run)
        time.sleep(args.interval)


def monitor_trade(args: argparse.Namespace) -> None:
    client = build_client(args)
    while True:
        pnl = get_trade_pnl(client, args.symbol, args.order_id, args.leg_side)
        levels = pnl_to_light_levels(
            pnl,
            max_pnl=Decimal(str(args.max_pnl)),
            min_backlight=args.min_backlight,
            max_backlight=args.max_backlight,
            min_box_value=args.min_box_value,
            max_box_value=args.max_box_value,
        )
        print_levels(f"{args.symbol.upper()} orderId={args.order_id}", levels)
        apply_levels(levels, dry_run=args.dry_run)
        time.sleep(args.interval)


def show_once(args: argparse.Namespace) -> None:
    client = build_client(args)
    if args.command == "position":
        pnl = get_position_pnl(client, args.symbol, args.position_side)
        prefix = args.symbol.upper()
    else:
        pnl = get_trade_pnl(client, args.symbol, args.order_id, args.leg_side)
        prefix = f"{args.symbol.upper()} orderId={args.order_id}"
    levels = pnl_to_light_levels(
        pnl,
        max_pnl=Decimal(str(args.max_pnl)),
        min_backlight=args.min_backlight,
        max_backlight=args.max_backlight,
        min_box_value=args.min_box_value,
        max_box_value=args.max_box_value,
    )
    print_levels(prefix, levels)
    apply_levels(levels, dry_run=args.dry_run)


def _add_common_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("symbol", help="USD-M Futures symbol, for example BTCUSDT")
    parser.add_argument("--mainnet", action="store_true", help="use real Binance USD-M Futures instead of testnet")
    parser.add_argument("--base-url", default=None, help="override Binance futures base URL")
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument("--recv-window", type=int, default=5000)
    parser.add_argument("--max-pnl", type=Decimal, default=DEFAULT_MAX_PNL, help="USDT PnL that maps to max brightness")
    parser.add_argument("--min-backlight", type=int, default=DEFAULT_MIN_BACKLIGHT)
    parser.add_argument("--max-backlight", type=int, default=DEFAULT_MAX_BACKLIGHT)
    parser.add_argument("--min-box-value", type=int, default=DEFAULT_MIN_BOX_VALUE)
    parser.add_argument("--max-box-value", type=int, default=DEFAULT_MAX_BOX_VALUE)
    parser.add_argument("--dry-run", action="store_true", help="print Binance/PnL data but do not touch the keyboard")


def _add_monitor_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL, help="poll interval in seconds")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Control MADE68 lights from Binance USD-M Futures testnet PnL.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    position = subparsers.add_parser("position", help="read one symbol position PnL once")
    _add_common_options(position)
    position.add_argument("--position-side", choices=("AUTO", "BOTH", "LONG", "SHORT"), default="AUTO")

    monitor = subparsers.add_parser("monitor", help="monitor one symbol position PnL continuously")
    _add_common_options(monitor)
    _add_monitor_options(monitor)
    monitor.add_argument("--position-side", choices=("AUTO", "BOTH", "LONG", "SHORT"), default="AUTO")

    trade = subparsers.add_parser("trade", help="estimate one order/trade leg PnL once")
    _add_common_options(trade)
    trade.add_argument("--order-id", type=int, required=True)
    trade.add_argument("--leg-side", choices=("AUTO", "LONG", "SHORT"), default="AUTO")

    monitor_trade_parser = subparsers.add_parser("monitor-trade", help="monitor one order/trade leg continuously")
    _add_common_options(monitor_trade_parser)
    _add_monitor_options(monitor_trade_parser)
    monitor_trade_parser.add_argument("--order-id", type=int, required=True)
    monitor_trade_parser.add_argument("--leg-side", choices=("AUTO", "LONG", "SHORT"), default="AUTO")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "monitor":
            monitor_position(args)
        elif args.command == "monitor-trade":
            monitor_trade(args)
        elif args.command in ("position", "trade"):
            show_once(args)
        else:
            parser.print_help()
            return 2
    except KeyboardInterrupt:
        return 130
    except (BinanceLightError, Made68LightError, requests.RequestException, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

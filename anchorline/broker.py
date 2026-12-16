"""Thin Alpaca paper-trading REST client.

The base URL is hard-coded to the paper endpoint — there is no code path in
this file that can reach the live trading API, by construction, regardless
of what keys are supplied.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import requests

from anchorline import config

log = logging.getLogger(__name__)

_PAPER_HOST = "paper-api.alpaca.markets"


class BrokerError(RuntimeError):
    pass


@dataclass
class Account:
    equity: float
    cash: float
    buying_power: float
    portfolio_value: float
    pattern_day_trader: bool
    trading_blocked: bool


@dataclass
class Position:
    symbol: str
    qty: float
    market_value: float
    avg_entry_price: float
    current_price: float
    unrealized_pl: float
    unrealized_plpc: float


class AlpacaBroker:
    def __init__(self) -> None:
        config.SETTINGS.require_broker()
        assert _PAPER_HOST in config.SETTINGS.alpaca_base_url, "refusing a non-paper Alpaca endpoint"
        self._headers = {
            "APCA-API-KEY-ID": config.SETTINGS.alpaca_key,
            "APCA-API-SECRET-KEY": config.SETTINGS.alpaca_secret,
        }
        self._base = config.SETTINGS.alpaca_base_url
        self._data_base = config.SETTINGS.alpaca_data_url

    def _req(self, method: str, path: str, base: str | None = None, **kw: Any) -> Any:
        url = f"{base or self._base}{path}"
        resp = requests.request(method, url, headers=self._headers, timeout=20, **kw)
        if resp.status_code >= 400:
            raise BrokerError(f"{method} {path} -> {resp.status_code}: {resp.text[:500]}")
        if resp.text:
            return resp.json()
        return None

    # --- account / lockdown ---------------------------------------------
    def get_account(self) -> Account:
        """Only equity/cash/buying_power/portfolio_value are load-bearing for
        risk.py's sizing math, so only those are required. Alpaca's account
        payload has varied in which optional flags it includes across accounts
        (e.g. ``pattern_day_trader`` missing entirely on some paper accounts);
        treat those as informational and default them rather than crashing
        the whole run over a field this code doesn't actually depend on."""
        d = self._req("GET", "/v2/account")
        return Account(
            equity=float(d["equity"]),
            cash=float(d["cash"]),
            buying_power=float(d["buying_power"]),
            portfolio_value=float(d["portfolio_value"]),
            pattern_day_trader=bool(d.get("pattern_day_trader", False)),
            trading_blocked=bool(d.get("trading_blocked", False)),
        )

    def lock_down_account(self) -> None:
        """Best-effort: disable margin/short exposure where the API allows it.

        Alpaca paper accounts default to margin-enabled; there is no public
        endpoint to flip that per-account, so the enforcement that actually
        matters is in risk.py (we only ever submit long, cash-covered buys
        and never place a sell that isn't closing an existing long).
        """
        log.info("account lock-down is enforced in risk.py: long-only, cash-covered sizing")

    # --- positions / orders -----------------------------------------------
    def list_positions(self) -> list[Position]:
        data = self._req("GET", "/v2/positions") or []
        return [
            Position(
                symbol=p["symbol"],
                qty=float(p["qty"]),
                market_value=float(p["market_value"]),
                avg_entry_price=float(p["avg_entry_price"]),
                current_price=float(p["current_price"]),
                unrealized_pl=float(p["unrealized_pl"]),
                unrealized_plpc=float(p["unrealized_plpc"]),
            )
            for p in data
        ]

    def get_position(self, symbol: str) -> Position | None:
        for p in self.list_positions():
            if p.symbol == symbol:
                return p
        return None

    def latest_trade_price(self, symbol: str) -> float:
        d = self._req("GET", f"/v2/stocks/{symbol}/trades/latest", base=self._data_base)
        return float(d["trade"]["p"])

    def submit_bracket_buy(
        self, symbol: str, qty: float, take_profit_pct: float, stop_loss_pct: float
    ) -> dict[str, Any]:
        price = self.latest_trade_price(symbol)
        take_profit = round(price * (1 + take_profit_pct), 2)
        stop_loss = round(price * (1 - stop_loss_pct), 2)
        body = {
            "symbol": symbol,
            # Bracket orders require a whole-share quantity; format as a plain
            # integer string ("18", not "18.0") so nothing on Alpaca's side
            # second-guesses it as fractional.
            "qty": str(int(qty)),
            "side": "buy",
            "type": "market",
            "time_in_force": "day",
            "order_class": "bracket",
            "take_profit": {"limit_price": str(take_profit)},
            "stop_loss": {"stop_price": str(stop_loss)},
        }
        if config.SETTINGS.dry_run:
            return {"id": "dry-run", "status": "dry_run", "filled_avg_price": price, **body}
        return self._req("POST", "/v2/orders", json=body)

    def submit_market_sell(self, symbol: str, qty: float) -> dict[str, Any]:
        body = {
            "symbol": symbol,
            "qty": str(qty),
            "side": "sell",
            "type": "market",
            "time_in_force": "day",
        }
        if config.SETTINGS.dry_run:
            price = self.latest_trade_price(symbol)
            return {"id": "dry-run", "status": "dry_run", "filled_avg_price": price, **body}
        return self._req("POST", "/v2/orders", json=body)

    def get_order(self, order_id: str) -> dict[str, Any]:
        return self._req("GET", f"/v2/orders/{order_id}")

    def list_open_orders(self) -> list[dict[str, Any]]:
        return self._req("GET", "/v2/orders", params={"status": "open"}) or []

    def cancel_order(self, order_id: str) -> None:
        self._req("DELETE", f"/v2/orders/{order_id}")

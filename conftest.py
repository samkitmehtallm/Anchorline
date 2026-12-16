from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field

import pytest

from anchorline import config as config_module


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    """Every test gets its own state directory and a safe, deterministic
    settings object — no real Alpaca/Gmail/LLM calls happen unless a test
    explicitly stubs them."""
    test_settings = dataclasses.replace(
        config_module.SETTINGS,
        state_dir=str(tmp_path),
        alpaca_key="test-key",
        alpaca_secret="test-secret",
        llm_api_key=None,
        gmail_address=None,
        gmail_app_password=None,
    )
    monkeypatch.setattr(config_module, "SETTINGS", test_settings)
    yield test_settings


@dataclass
class FakePosition:
    symbol: str
    qty: float
    avg_entry_price: float
    current_price: float

    @property
    def market_value(self) -> float:
        return self.qty * self.current_price

    @property
    def unrealized_pl(self) -> float:
        return (self.current_price - self.avg_entry_price) * self.qty

    @property
    def unrealized_plpc(self) -> float:
        return (self.current_price - self.avg_entry_price) / self.avg_entry_price


@dataclass
class FakeAccount:
    equity: float = 100_000.0
    cash: float = 100_000.0
    buying_power: float = 100_000.0
    portfolio_value: float = 100_000.0
    pattern_day_trader: bool = False
    trading_blocked: bool = False


class FakeBroker:
    """Implements the subset of AlpacaBroker's interface the agent code uses,
    backed by in-memory state instead of HTTP calls."""

    def __init__(self, prices: dict[str, float] | None = None):
        self.account = FakeAccount()
        self.positions: dict[str, FakePosition] = {}
        self.prices: dict[str, float] = prices or {}
        self.orders: dict[str, dict] = {}
        self._order_seq = 0

    def set_price(self, symbol: str, price: float) -> None:
        self.prices[symbol] = price
        if symbol in self.positions:
            self.positions[symbol].current_price = price

    def _next_id(self) -> str:
        self._order_seq += 1
        return f"order-{self._order_seq}"

    def get_account(self) -> FakeAccount:
        return self.account

    def list_positions(self) -> list[FakePosition]:
        return list(self.positions.values())

    def get_position(self, symbol: str) -> FakePosition | None:
        return self.positions.get(symbol)

    def latest_trade_price(self, symbol: str) -> float:
        return self.prices.get(symbol, 100.0)

    def submit_bracket_buy(self, symbol, qty, take_profit_pct, stop_loss_pct):
        price = self.latest_trade_price(symbol)
        cost = price * qty
        self.account.cash -= cost
        if symbol in self.positions:
            pos = self.positions[symbol]
            pos.qty += qty
        else:
            self.positions[symbol] = FakePosition(symbol, qty, price, price)
        order_id = self._next_id()
        order = {"id": order_id, "status": "filled", "filled_avg_price": price, "symbol": symbol}
        self.orders[order_id] = order
        return order

    def submit_market_sell(self, symbol, qty):
        price = self.latest_trade_price(symbol)
        pos = self.positions.get(symbol)
        if pos:
            pos.qty -= qty
            if pos.qty <= 1e-9:
                del self.positions[symbol]
        self.account.cash += price * qty
        order_id = self._next_id()
        order = {"id": order_id, "status": "filled", "filled_avg_price": price, "symbol": symbol}
        self.orders[order_id] = order
        return order

    def get_order(self, order_id: str) -> dict:
        return self.orders.get(order_id, {})

    def list_open_orders(self) -> list[dict]:
        return []

    def cancel_order(self, order_id: str) -> None:
        self.orders.pop(order_id, None)


@pytest.fixture
def fake_broker() -> FakeBroker:
    return FakeBroker()

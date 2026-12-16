from __future__ import annotations

from anchorline.broker import AlpacaBroker


class _FakeResponse:
    def __init__(self, json_data, status=200):
        self._json = json_data
        self.status_code = status
        self.text = "ok"

    def json(self):
        return self._json


def test_get_account_tolerates_missing_optional_fields(monkeypatch, isolated_state):
    # Reproduces a real failure: a live Alpaca paper account returned an /v2/account
    # payload without "pattern_day_trader" at all, and a direct d["pattern_day_trader"]
    # crashed every single run with a KeyError. Only the four numeric fields are
    # actually required by risk.py; everything else must degrade gracefully.
    payload = {
        "equity": "100000.00",
        "cash": "100000.00",
        "buying_power": "200000.00",
        "portfolio_value": "100000.00",
        # pattern_day_trader and trading_blocked deliberately omitted
    }
    monkeypatch.setattr(
        "anchorline.broker.requests.request",
        lambda *a, **k: _FakeResponse(payload),
    )
    account = AlpacaBroker().get_account()
    assert account.equity == 100000.0
    assert account.pattern_day_trader is False
    assert account.trading_blocked is False

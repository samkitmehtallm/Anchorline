from __future__ import annotations

from anchorline import trust


def test_new_source_starts_neutral():
    assert trust.get_trust("new_source", "earnings") == 0.5


def test_losing_source_counts_for_less_over_time():
    before = trust.get_trust("benzinga", "earnings")
    trust.record_outcome("benzinga", "earnings", profitable=False, magnitude=1.0)
    trust.record_outcome("benzinga", "earnings", profitable=False, magnitude=1.0)
    trust.record_outcome("benzinga", "earnings", profitable=False, magnitude=1.0)
    after = trust.get_trust("benzinga", "earnings")
    assert after < before


def test_winning_source_gains_trust():
    before = trust.get_trust("sec_edgar", "filing")
    for _ in range(3):
        trust.record_outcome("sec_edgar", "filing", profitable=True, magnitude=1.0)
    after = trust.get_trust("sec_edgar", "filing")
    assert after > before


def test_trust_is_per_source_and_event_type():
    trust.record_outcome("alpaca", "earnings", profitable=False, magnitude=2.0)
    assert trust.get_trust("alpaca", "legal") == 0.5  # unaffected — different event type

"""Learned trust per (source, event_type), updated after every closed trade.

A simple Beta(wins, losses) counter: each closed trade is one Bernoulli
observation (profitable / not), added to the pair that produced it. Priors
of (1, 1) start every new source at 0.5 trust — unproven, not distrusted —
and trust converges toward the source's real hit rate as evidence builds.
A source that keeps leading the system wrong sees its loss count climb
faster than its win count, so its trust — and therefore its weight in the
next day's score — drops, exactly as the committee asked for.
"""
from __future__ import annotations

from anchorline import storage
from anchorline.models import SourceTrust

_KEY = lambda source, event_type: f"{source}::{event_type}"  # noqa: E731


def _load() -> dict[str, SourceTrust]:
    raw = storage.load("sources")
    out = {}
    for row in raw:
        st = SourceTrust(source=row["source"], event_type=row["event_type"],
                          wins=row.get("wins", 1.0), losses=row.get("losses", 1.0))
        out[_KEY(st.source, st.event_type)] = st
    return out


def _save(table: dict[str, SourceTrust]) -> None:
    storage.save("sources", [st.to_dict() for st in table.values()])


def get_trust(source: str, event_type: str) -> float:
    table = _load()
    st = table.get(_KEY(source, event_type))
    return st.trust if st else 0.5


def record_outcome(source: str, event_type: str, profitable: bool, magnitude: float = 1.0) -> None:
    """``magnitude`` lets a bigger win/loss move trust a bit more than a wash."""
    table = _load()
    key = _KEY(source, event_type)
    st = table.get(key) or SourceTrust(source=source, event_type=event_type)
    weight = max(0.25, min(2.0, magnitude))
    if profitable:
        st.wins += weight
    else:
        st.losses += weight
    table[key] = st
    _save(table)


def all_trust() -> list[dict]:
    return [st.to_dict() for st in _load().values()]

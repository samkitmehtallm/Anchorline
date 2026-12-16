# Anchorline Capital — news-driven trading pilot

**Live dashboard:** https://anchorline-capital-sigma.vercel.app/dashboard/index.html
(currently showing the zero-state — it's a static snapshot deployed ahead of the
pilot; see **Keeping the live dashboard in sync** below for how it updates once the
agent is running.)

An autonomous system that reads public news and SEC filings, opens short-term long
positions in US stocks **only** when a specific news event justifies one, and closes
them within three trading days. It trades a **paper** Alpaca account ($100,000 of
pretend money) over the pilot window, **14–18 December 2026**, unattended.

*A learning exercise. Paper money only. Not investment advice.*

## Why it's built this way

The brief sets two owners with different instincts — Mr Anand wants the system to
chase whatever looks hottest; Karthik wants every decision explainable and bounded.
The architecture is built around Karthik's version: every limit the committee set
lives in exactly one place ([`anchorline/risk.py`](anchorline/risk.py)), every trade
carries a written, checkable reason, and nothing the system does is irreversible
within a run — a second run reconciles against the broker rather than repeating
itself.

## How a run works

```
GitHub Actions, every ~10 min (trade) + once daily before the US open (report)
   │
   ├─ 1. Inbox     verified mail from squad_1@pg27.mesaschool.co changes the rules
   ├─ 2. Untracked  any broker position without a matching trade record is closed
   ├─ 3. Reconcile  broker-side stop/take-profit fills are picked up as closes
   ├─ 4. Exits      day-3 forced exit; oversized positions trimmed back to 10%
   ├─ 5. News       Alpaca/Benzinga news · SEC EDGAR 8-K/10-Q/10-K · Fed releases
   ├─ 6. Decide     one LLM call per new item: buy/skip, conviction, written reason
   │                score = 0.65 × conviction + 0.35 × learned source trust
   ├─ 7. Enter      risk checks → bracket order (market buy + stop-loss + take-profit)
   ├─ 8. Learn      every closed trade updates its (source, event type) trust
   ├─ 9. Report     evening email, once/day, before the US open
   └─ 10. Commit    data/*.json is committed back — git history is the audit trail
                                       │
                         dashboard/ (static site) reads data/ ── 3 views
```

## The committee's rules, and where each is enforced

| Rule | Enforced in |
|---|---|
| Every position comes from a specific news event | [`trader.generate_entries`](anchorline/trader.py) only enters from a scored `NewsItem`; every `Trade` stores the headline, source, URL and a written reason. `close_untracked_positions` closes anything that isn't backed by a trade record. |
| Sold within 3 trading days | [`risk.planned_exit_date`](anchorline/risk.py) computes the deadline in trading days (skips weekends/holidays via [`clock.py`](anchorline/clock.py)); `trader.enforce_exit_rules` force-sells at the deadline regardless of P&L. |
| No single stock above 10% of the portfolio | `risk.size_entry` caps new entries; `risk.trim_oversized` trims a position back under the cap if a favorable move pushes it over. |
| Account must never run out of cash | `risk.size_entry` reserves a configurable % of equity as uninvested cash before sizing any buy; the broker is never asked to short or use margin. |
| ≥ 20 completed trades, but no trade without a good reason | `risk.min_conviction_floor` sets the day's conviction bar; it only relaxes if the system is genuinely behind pace, and never below a floor — so a quiet day can still pass with zero trades. |
| Every trade has a checkable written reason | `Decision.reason` / `Trade.reason`, shown in the evening email and on every dashboard view, next to the source link. |
| The system picks its sources and learns how far to trust them | [`trust.py`](anchorline/trust.py): a Beta(wins, losses) counter per (source, event type), updated after every closed trade. |
| Follow emailed changes to the conditions | [`inbox.py`](anchorline/inbox.py) + [`rules_email.py`](anchorline/rules_email.py): sender is verified via SPF/DKIM/DMARC, a deterministic regex parser handles concrete numeric changes, an LLM pass handles looser phrasing, and anything unmapped becomes a standing instruction rather than being dropped. |

## Safety checks on decisions

- Long-only: the decision prompt only ever considers a long position; a "buy" is
  overridden to "skip" if the headline itself reads as negative (`decide.py`).
- If the LLM is unavailable or returns something unusable, a conservative rule-based
  fallback decides instead, and the trade's reason says so.
- Rule-change emails are parsed by a deterministic regex pass *and* an LLM pass — a
  concrete numeric limit ("keep 30% in cash") is always enforced, not just noted, and
  every numeric change is clamped to the committee's own bounds (e.g. the 10% cap can
  be tightened by email, never loosened).
- Only mail from `squad_1@pg27.mesaschool.co`, verified by Gmail's own SPF/DKIM/DMARC
  results, can change anything. Everything else is logged and shown on the dashboard,
  never acted on.

## Dashboard — three views

- [`dashboard/index.html`](dashboard/index.html) (Karthik): every trade, open positions,
  learned source trust, rule changes, email activity, and the running LLM cost.
- [`dashboard/family.html`](dashboard/family.html) (a family's point of contact): that
  family's proportional share of the portfolio and its trades. **Family allocation
  shares are assumed equal across the 14 families** (`data/families.json`) — the brief
  doesn't specify each family's actual contribution.
- [`dashboard/owner.html`](dashboard/owner.html) (Mr Anand): headline value, return,
  trade count, current exposure/cash/risk — nothing else.

Colors follow stock-market convention (green = gains/buys, red = losses/sells); all
other text is black. It's a static site with no build step — it reads `data/*.json`
directly, so wherever it's hosted, point `window.ANCHORLINE_DATA_BASE` (in
[`dashboard/config.js`](dashboard/config.js)) at wherever `data/` is served from (see
comments in that file for same-repo vs. separately-hosted deployments).

## Running cost

Shown on the dashboard and in each report: `data/costs.json` counts LLM calls per day
and multiplies by a documented per-call estimate (`anchorline/costs.py`) — approximate
by design, but enough to show the pilot's real operating cost.

## Setup

1. **Alpaca paper account** — sign up at alpaca.markets, choose the **paper** account,
   and generate an API key pair. Never use a live account.
2. **Gmail** — a Gmail address with an [App Password](https://myaccount.google.com/apppasswords)
   (not your normal password) for sending reports and reading rule-change mail.
3. **LLM key** — an Anthropic API key (default), or set `LLM_PROVIDER` to point at an
   OpenAI-compatible endpoint instead.
4. Add these as **repository secrets** (Settings → Secrets and variables → Actions):

   | Secret | Value |
   |---|---|
   | `ALPACA_API_KEY`, `ALPACA_SECRET_KEY` | Alpaca **paper** keys |
   | `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` | the system's Gmail + app password |
   | `LLM_API_KEY` | your LLM provider key |

   Optional **repository variables**: `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`,
   `DASHBOARD_URL`, `PILOT_START`, `PILOT_END`.

5. Run once manually: Actions → pilot → Run workflow (tick *dry run* first).
6. Point the live dashboard at this repo's data (see below), and set `DASHBOARD_URL`
   to its address.

## Keeping the live dashboard in sync

A snapshot of `dashboard/` + `data/` is already deployed at
https://anchorline-capital-sigma.vercel.app — this was pushed directly from this
build, ahead of any GitHub repo, so right now it only shows the empty-state seed
data. Once you've pushed this project to your own GitHub repo, connect that same
Vercel project to it (Vercel dashboard → Project → Settings → Git → Connect) so
every commit the pilot's GitHub Action makes to `data/*.json` triggers a fresh
deploy automatically — no manual redeploy needed after that. If you'd rather host
the dashboard somewhere else entirely (GitHub Pages, Netlify, etc.), any static
host works the same way; just update `dashboard/config.js` per the comment there
if `dashboard/` and `data/` end up served from different places.

## Testing

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
```

21 offline tests run against an in-memory fake broker (`tests/conftest.py`) — no real
Alpaca, Gmail, or LLM calls are made. They cover position sizing against the 10% cap
and cash reserve, the 3-trading-day exit deadline (including weekend skipping),
source-trust learning, email rule-change parsing (including clamping to committee
bounds), and the trading loop's reconcile / exit / untracked-position / entry logic.

## Code map

```
anchorline/config.py       environment-driven settings (paper endpoint hard-coded)
anchorline/rules.py        effective rule values: defaults + emailed overrides
anchorline/risk.py         position sizing, 10% cap, 3-day deadline, conviction floor
anchorline/trust.py        learned trust per (source, event type)
anchorline/news.py         Alpaca news, SEC EDGAR filings, Fed releases
anchorline/decide.py       LLM decision + rule-based fallback + long-only sanity check
anchorline/trader.py       one run: reconcile, exits, entries, learning
anchorline/mailer.py       Gmail SMTP/IMAP, sender verification
anchorline/rules_email.py  regex + LLM parsing of rule-change emails
anchorline/inbox.py        ties mailer + rules_email together, logs everything
anchorline/report.py       the evening email
anchorline/run.py          entrypoint: `python -m anchorline.run {trade|report}`
dashboard/                 static site, three views, reads data/*.json
data/                      live state — the audit trail, committed every run
```

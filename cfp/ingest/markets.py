"""Prediction-market prices for the College Football Playoff, for comparison with the model only.

The model never reads these. Source: Kalshi's public market-data API (no account or key needed). Every response
is cached under data/cache/markets/; a snapshot of the parsed prices is written to data/markets/ so the hosted
dashboard can show it without calling Kalshi itself.

Implied probability = midpoint of the best bid and best ask. The last traded price is kept but not used: on thin
contracts it can be weeks old (a team at bid 0 / ask 1 cent can show a last price of 27 cents).
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from cfp import data
from cfp.config import DATA
from cfp.ingest import http

KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
SNAP_DIR = DATA / "markets"
LATEST = SNAP_DIR / "kalshi_latest.csv"
UA = {"User-Agent": "cfp-predictor (research; reads public market data)"}

# market -> Kalshi event tickers, 2026-27 season
EVENTS = {**{f"seed_{k}": f"KXNCAAFSEED-27S{k}" for k in range(1, 13)},
          "field": "KXNCAAFPLAYOFF-26", "bye": "KXNCAAFTOPSEED-27T4", "champion": "KXNCAAF-27"}
ALIAS = {"Miami (FL)": "Miami", "Miami FL": "Miami", "Miami (OH)": "Miami (OH)", "Ole Miss": "Ole Miss", "BYU": "BYU",
         "UTSA": "UTSA", "UCF": "UCF", "USC": "USC", "UConn": "UConn", "Pitt": "Pittsburgh", "App. St.": "App State",
         "Appalachian St.": "App State", "Southern Miss": "Southern Miss", "Hawaii": "Hawai'i", "San Jose St.": "San José State",
         "North Carolina St.": "NC State", "UMass": "Massachusetts"}


def _num(x) -> float | None:
    try:
        return float(x) if x not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _team(name: str, known: set[str]) -> str | None:
    n = ALIAS.get(name, name)
    if n in known:
        return n
    n2 = re.sub(r"\bSt\.$", "State", n).replace(" St. ", " State ")
    if n2 in known:
        return n2
    return None


def fetch(force: bool = False) -> pd.DataFrame:
    """All CFP markets for the current season as one long table. Raises http.FetchError on a failed request."""
    known = set(data.membership().team)
    rows = []
    for market, ev in EVENTS.items():
        d = http.get(f"{KALSHI}/events/{ev}", {"with_nested_markets": "true"}, namespace="markets",
                     name=f"kalshi_{ev}", headers=UA, force=force, max_age_s=1800)
        for m in d.get("markets") or d.get("event", {}).get("markets", []):
            bid, ask = _num(m.get("yes_bid_dollars")), _num(m.get("yes_ask_dollars"))
            name = m.get("yes_sub_title") or ""
            rows.append({"market": market, "event": ev, "ticker": m.get("ticker"), "team_kalshi": name,
                         "team": _team(name, known), "bid": bid, "ask": ask,
                         "mid": (bid + ask) / 2 if bid is not None and ask is not None and ask > 0 else None,
                         "last": _num(m.get("last_price_dollars")), "volume": _num(m.get("volume_fp")),
                         "open_interest": _num(m.get("open_interest_fp")), "status": m.get("status"),
                         "result": m.get("result") or ""})
    df = pd.DataFrame(rows)
    df["fetched_utc"] = str(pd.Timestamp.now(tz="UTC"))[:19]
    return df


def snapshot(force: bool = False) -> Path:
    df = fetch(force=force)
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = df["fetched_utc"].iloc[0].replace(":", "").replace(" ", "T")[:15]
    df.to_csv(SNAP_DIR / f"kalshi_{stamp}.csv", index=False)
    df.to_csv(LATEST, index=False)
    return LATEST


def load_latest(before: pd.Timestamp | None = None) -> pd.DataFrame | None:
    """The newest snapshot, or the newest one fetched before `before` (used to score the markets on what they
    said before the committee's announcement, not after)."""
    if before is None:
        return pd.read_csv(LATEST) if LATEST.exists() else None
    snaps = []
    for f in sorted(SNAP_DIR.glob("kalshi_20*.csv")):
        d = pd.read_csv(f)
        if pd.Timestamp(d["fetched_utc"].iloc[0], tz="UTC") < before:
            snaps.append(d)
    return snaps[-1] if snaps else None

"""Model against prediction markets: the same questions, side by side, and scored once the answers are known.

Market probability = midpoint of the best bid and ask. A contract nobody will buy even at 1 cent (bid 0) counts as 0;
otherwise dozens of 0-bid / 1-cent-ask longshots would each add half a cent. If a question's prices then add up to
more than must happen (1 team per seed, 4 byes, 12 in the field, 1 champion), they are scaled down to that total,
which removes the exchange's built-in margin. The bid-ask range is kept so thin markets can be seen for what they are.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TOTALS = {**{f"seed_{k}": 1.0 for k in range(1, 13)}, "field": 12.0, "bye": 4.0, "champion": 1.0}
LABEL = {**{f"seed_{k}": f"No. {k} seed" for k in range(1, 13)}, "field": "Make the playoff",
         "bye": "Top-4 seed (bye)", "champion": "Win the national title"}


def market_probs(mk: pd.DataFrame) -> pd.DataFrame:
    d = mk[mk.team.notna() & mk.mid.notna()].copy()
    d["raw"] = np.where(d["bid"].fillna(0) > 0, d["mid"], 0.0)
    tot = d["market"].map(TOTALS)
    s_ = d.groupby("market")["raw"].transform("sum")
    d["p"] = np.where(s_ > tot, d["raw"] * tot / s_, d["raw"])
    d["p"] = d["p"].clip(upper=1.0)
    d["spread"] = d["ask"] - d["bid"]
    return d[["market", "team", "p", "raw", "bid", "ask", "spread", "open_interest", "fetched_utc"]]


def model_probs(sim) -> pd.DataFrame:
    rows = []
    for t, r in sim.seeds.iterrows():
        for k, v in r.items():
            rows.append({"market": f"seed_{int(k)}", "team": t, "model": float(v)})
    tt = sim.teams.set_index("team")
    for col, mk in (("p_field", "field"), ("p_bye", "bye"), ("p_champion", "champion")):
        rows += [{"market": mk, "team": t, "model": float(v)} for t, v in tt[col].items()]
    return pd.DataFrame(rows)


def compare(mk: pd.DataFrame, sim=None, model: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per (question, team) that either side gives at least a 1% chance. `model` (from model_probs, or a
    frozen copy of it) is used if given, else it is computed from `sim`."""
    m, s = market_probs(mk), (model if model is not None else model_probs(sim))
    d = m.merge(s, on=["market", "team"], how="outer")
    d["p"] = d["p"].fillna(0.0); d["model"] = d["model"].fillna(0.0)
    d = d[(d.p >= 0.01) | (d.model >= 0.01)].copy()
    d["diff"] = d["model"] - d["p"]
    d["question"] = d["market"].map(LABEL)
    return d


def outcomes(season: int) -> dict[str, dict[str, float]] | None:
    """Actual answers once the committee's final ranking is in the database: {market: {team: 0/1}}.
    The national title is not known until January and is left out."""
    from cfp import data
    from cfp.committee import dataset
    from cfp.committee.backtest import field_of
    rel = data.releases()
    fin = rel[(rel.season == season) & rel.is_final]
    if fin.empty:
        return None
    r = fin.iloc[0]
    R = dataset.build_release(season, r.cutoff, int(r.release_no), True)
    ranked = np.where(~np.isnan(R.rank))[0]
    rest = np.setdiff1d(np.arange(R.st.n), ranked)
    order = np.concatenate([ranked[np.argsort(R.rank[ranked])], rest[np.argsort(R.raw["proxy_rank"].to_numpy()[rest])]])
    fld = field_of(order, R)
    seed_of = {R.st.names[t]: k + 1 for k, t in enumerate(fld.seeds)}
    out: dict[str, dict[str, float]] = {f"seed_{k}": {} for k in range(1, 13)}
    for team, k in seed_of.items():
        out[f"seed_{k}"][team] = 1.0
    out["field"] = {t: 1.0 for t in seed_of}
    out["bye"] = {t: 1.0 for t, k in seed_of.items() if k <= 4}
    out["_seed_of"] = seed_of
    return out


def score(cmp: pd.DataFrame, res: dict) -> pd.DataFrame:
    """Brier score (lower is better) for model and market on each group of questions, over every team either side
    priced, plus how often each side's favourite was right."""
    rows = []
    for grp, mks in (("Exact seed (1–12)", [f"seed_{k}" for k in range(1, 13)]), ("Make the playoff", ["field"]),
                     ("Top-4 seed (bye)", ["bye"])):
        d = cmp[cmp.market.isin(mks)].copy()
        if d.empty:
            continue
        d["y"] = [res.get(m, {}).get(t, 0.0) for m, t in zip(d.market, d.team)]
        row = {"Questions": grp, "Team-questions scored": len(d),
               "Model Brier": float(((d.model - d.y) ** 2).mean()), "Market Brier": float(((d.p - d.y) ** 2).mean())}
        if grp.startswith("Exact"):
            fav_m = d.loc[d.groupby("market").model.idxmax()]
            fav_k = d.loc[d.groupby("market").p.idxmax()]
            row["Model favourite right"] = f"{int(fav_m.y.sum())} of {len(fav_m)}"
            row["Market favourite right"] = f"{int(fav_k.y.sum())} of {len(fav_k)}"
        rows.append(row)
    return pd.DataFrame(rows)


# Selection Day show start: market and model numbers are frozen as they stood before it
SHOW_START = {2026: pd.Timestamp("2026-12-06 17:00", tz="UTC")}


def model_file(season: int):
    from cfp.config import DATA
    return DATA / "markets" / f"model_{season}_selection_day.csv"


def freeze_model(sim, season: int) -> None:
    """Save the model's Selection Day probabilities so they can be scored after the next update replaces them."""
    p = model_file(season)
    p.parent.mkdir(parents=True, exist_ok=True)
    model_probs(sim).to_csv(p, index=False)

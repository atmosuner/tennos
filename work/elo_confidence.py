"""Elo Confidence Index (ECI): how sure we are that a player's Kortex Elo reflects their
current level. 0-100, deterministic, display-only: it never feeds the rating, the RD, ranks
or any win probability. Research, backtests and every decision: docs/ELO_CONFIDENCE.md.

Model (eci-1): a *shadow* rating deviation, replayed next to the production RD inside
build_ratings.py with the same Glicko-1 shrink per match but its own constants:

    new player          s = SH_START
    idle dt days        s = min(SH_CAP, sqrt(s^2 + SH_GROWTH^2 * dt))
    after a match       s = max(SH_FLOOR, 1 / sqrt(1/s^2 + Q^2 g(s_opp)^2 E (1-E)))
                        E = 1 / (1 + 10^(-g(s_opp) (r - r_opp) / SCALE)),  Q = ln10 / SCALE

The production RD (start 100, cap 100) is well calibrated as the SD of the rating error
between 60 and 80, but its cap hides real uncertainty: players at RD 100 had an empirical
error of ~125 Elo, ~145 after a year away. The shadow constants were fitted by maximum
likelihood on future results with the rating frozen (fit window only), and the shadow RD
times CONF_SIGMA_SCALE estimates the rating error SD in Elo points.

Score: log scale between a new player's uncertainty (SH_START -> 0) and the floor
(SH_FLOOR -> 100); every 10% less rating error is ~8.7 points:

    score = 100 * ln(SH_START / s) / ln(SH_START / SH_FLOOR), clipped to [0, 100]

Mirrored in work/web/metrics.js (levels, provisional, reasons); tests/test_mirrors.py.
Standard library only.
"""
from __future__ import annotations

import math

CONF_MODEL_VERSION = "eci-1"
SH_START = 200.0          # shadow RD of a new player
SH_FLOOR = 60.0           # floor after many matches (same as production RD_MIN)
SH_CAP = 250.0            # idle growth cap (production caps at 100)
SH_GROWTH = 6.0           # shadow RD^2 grows by SH_GROWTH^2 per idle day
CONF_SIGMA_SCALE = 0.873  # rating error SD (Elo pts) ~= CONF_SIGMA_SCALE * shadow RD
PROVISIONAL_MATCHES = 15  # fewer rated matches -> "Geçici" (newcomers underrated ~+35 Elo)
# (min score, key, Turkish label), highest first
LEVELS = ((90, "very_high", "Çok yüksek"), (75, "high", "Yüksek"), (60, "moderate", "Orta"),
          (40, "low", "Düşük"), (0, "very_low", "Çok düşük"))
LONG_IDLE_DAYS = 180
RECENT_DAYS = 60
LIMITED_MATCHES = 30


def _g(rd: float, q: float) -> float:
    return 1.0 / math.sqrt(1.0 + 3.0 * q * q * rd * rd / math.pi ** 2)


def shadow_grow(s: float, idle_days: float) -> float:
    """Shadow RD after `idle_days` without a match."""
    return min(SH_CAP, math.sqrt(s * s + SH_GROWTH ** 2 * max(0.0, idle_days)))


def shadow_after(s: float, s_opp: float, r: float, r_opp: float, scale: float) -> float:
    """Shadow RD after one rated match (s, s_opp: both sides' pre-match shadow RD)."""
    q = math.log(10) / scale
    g = _g(s_opp, q)
    e = 1.0 / (1.0 + 10 ** (-g * (r - r_opp) / scale))
    return max(SH_FLOOR, math.sqrt(1.0 / (1.0 / (s * s) + q * q * g * g * e * (1.0 - e))))


def score(s: float | None) -> float | None:
    """0-100 confidence from a shadow RD (None -> None)."""
    if s is None or not math.isfinite(s) or s <= 0:
        return None
    v = 100.0 * math.log(SH_START / s) / math.log(SH_START / SH_FLOOR)
    return max(0.0, min(100.0, v))


def sigma(s: float) -> float:
    """Estimated rating error SD in Elo points (research/diagnostics only)."""
    return CONF_SIGMA_SCALE * s


def level(sc: float | None) -> str:
    if sc is None:
        return "unavailable"
    return next(key for lo, key, _ in LEVELS if sc >= lo)


def provisional(matches: int | None) -> bool:
    return (matches or 0) < PROVISIONAL_MATCHES


def reasons(sc: float | None, matches: int | None, idle_days: int | None) -> list[str]:
    """Machine-readable reason codes, from the model's own drivers only (match evidence
    and time since the last match). Same rules as metrics.js eloConf."""
    if sc is None:
        return ["NO_RATED_MATCHES"]
    n = matches or 0
    out = []
    if n < PROVISIONAL_MATCHES:
        out.append("PROVISIONAL_RATING")
    elif n < LIMITED_MATCHES:
        out.append("LIMITED_MATCH_HISTORY")
    if idle_days is not None and idle_days > LONG_IDLE_DAYS:
        out.append("LONG_INACTIVITY")
    elif idle_days is not None and idle_days <= RECENT_DAYS:
        out.append("RECENT_MATCH_EVIDENCE")
    if sc >= LEVELS[0][0]:
        out.append("RATING_WELL_ESTABLISHED")
    elif sc < LEVELS[3][0]:
        out.append("HIGH_RATING_UNCERTAINTY")
    return out

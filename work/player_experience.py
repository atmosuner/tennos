"""Player experience classification (docs/PLAYER_EXPERIENCE.md).

Single source of truth for the user-facing experience levels and the research bands.
work/web/metrics.js mirrors EXPERIENCE (tests/test_player_experience.py checks it).

Experience = how much competitive match history Kortex has observed for a player. It is
not playing strength (that is the Elo) and not the reliability of the rating (that is the
Elo confidence index, work/elo_confidence.py). The three are kept apart on purpose:
a "Başlangıç" player can be strong, a "Çok deneyimli" player can have a low Elo or a
stale rating.

Count: completed matches only (result_type 'completed', both players known). Walkovers,
double walkovers, byes, retirements, placeholders, scheduled and unknown/abandoned rows do
not count. The count has no time component, so inactivity never lowers it; it is derived
from the current match data on every read, so a data correction (e.g. a match re-labelled
as a walkover) is reflected at once.

Thresholds come from the Player Experience & Elo Convergence research
(branch research/player-experience-convergence, work/research_player_experience.py):
initial-rating sensitivity falls from ~100 (0 matches) to ~54 (1-4), ~27 (5-9), ~15
(10-19), ~9 (20-29), ~5 (30-49) and ~2 or less (50+), by completed-match band.
Nothing here feeds the Elo, RD, the confidence index or win probabilities.
"""
from __future__ import annotations

import bisect
import math
from collections.abc import Iterable

EXPERIENCE_VERSION = "pxp-1"

# Only these result types count as experience.
COUNTED_RESULT_TYPES = ("completed",)

# (minimum completed matches, key, Turkish label), highest first.
LEVELS = (
    (50, "highly_experienced", "Çok deneyimli"),
    (30, "experienced", "Deneyimli"),
    (20, "established", "Yerleşen"),
    (10, "intermediate", "Orta deneyimli"),
    (5, "developing", "Gelişen"),
    (0, "beginner", "Başlangıç"),
)
UNAVAILABLE = ("unavailable", "Bilinmiyor")

# Detailed 11-segment banding kept for research and backtests (same as the research script).
RESEARCH_BOUNDS = (0, 1, 5, 10, 20, 30, 50, 75, 100, 150, 250)
RESEARCH_LABELS = ("0", "1-4", "5-9", "10-19", "20-29", "30-49", "50-74", "75-99",
                   "100-149", "150-249", "250+")


def normalize_count(n) -> int | None:
    """A usable match count, or None for missing/invalid input (None, bool, NaN, inf,
    negative, non-integral or non-numeric)."""
    if n is None or isinstance(n, bool):
        return None
    if isinstance(n, int):
        return n if n >= 0 else None
    if isinstance(n, float):
        if not math.isfinite(n) or n < 0 or n != int(n):
            return None
        return int(n)
    return None


def completed_count(result_types: Iterable) -> int:
    """Completed matches in an iterable of result_type values (anything else is skipped)."""
    return sum(1 for t in result_types if t in COUNTED_RESULT_TYPES)


def level(n) -> tuple[str, str]:
    """(key, Turkish label) for a completed-match count; UNAVAILABLE for invalid input."""
    n = normalize_count(n)
    if n is None:
        return UNAVAILABLE
    for lo, key, label in LEVELS:
        if n >= lo:
            return key, label
    return UNAVAILABLE  # unreachable: the last level starts at 0


def research_band(n) -> str | None:
    """The 11-segment research band label, or None for invalid input."""
    n = normalize_count(n)
    if n is None:
        return None
    return RESEARCH_LABELS[bisect.bisect_right(RESEARCH_BOUNDS, n) - 1]

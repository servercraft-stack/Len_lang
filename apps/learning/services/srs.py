"""
Pure SM-2 spaced-repetition logic. No Django imports, so it's trivial to unit-test
and to swap for FSRS later.

quality: 0-5   (0-2 = failed/forgot, 3 = hard, 4 = good, 5 = easy)
"""
from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class SRSState:
    ease: float = 2.5
    interval: int = 0       # days
    repetitions: int = 0    # consecutive successful reviews


def review(state: SRSState, quality: int, today: date) -> tuple[SRSState, date]:
    if not 0 <= quality <= 5:
        raise ValueError("quality must be between 0 and 5")

    ease = max(1.3, state.ease + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))

    if quality < 3:                      # forgot: start over, see it again tomorrow
        repetitions, interval = 0, 1
    else:
        repetitions = state.repetitions + 1
        if state.repetitions == 0:
            interval = 1
        elif state.repetitions == 1:
            interval = 6
        else:
            interval = max(1, round(state.interval * state.ease))

    return SRSState(ease, interval, repetitions), today + timedelta(days=interval)

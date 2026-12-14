from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.time import ensure_aware

SHANGHAI = ZoneInfo('Asia/Shanghai')
INTERVALS = (1, 3, 7, 14, 30)


@dataclass(frozen=True)
class ReviewCandidate:
    question_id: UUID
    due_date: date
    pending: bool
    error_count: int = 0


def business_date(now: datetime) -> date:
    return ensure_aware(now).astimezone(SHANGHAI).date()


def first_due(confirmed_at: datetime) -> date:
    return business_date(confirmed_at) + timedelta(days=1)


def next_review(today: date, streak: int, success: bool, intervals=INTERVALS) -> tuple[int, date]:
    next_streak = streak + 1 if success else 0
    interval = intervals[min(next_streak, len(intervals) - 1)]
    return next_streak, today + timedelta(days=interval)


def due_candidates(
    candidates: list[ReviewCandidate], today: date, remaining: int, paused: bool,
) -> list[ReviewCandidate]:
    if paused or remaining <= 0:
        return []
    eligible = sorted(
        (candidate for candidate in candidates if candidate.due_date <= today),
        key=lambda candidate: (not candidate.pending, candidate.due_date,
                               -candidate.error_count, candidate.question_id),
    )
    unique = {}
    for candidate in eligible:
        unique.setdefault(candidate.question_id, candidate)
    return list(unique.values())[:remaining]

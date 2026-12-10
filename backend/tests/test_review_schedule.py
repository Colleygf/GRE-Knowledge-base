from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest

from app.services.review_schedule import ReviewCandidate, business_date, due_candidates, first_due, next_review


def test_shanghai_midnight_and_initial_due():
    before = datetime(2026, 12, 10, 15, 59, 59, tzinfo=UTC)
    after = before + timedelta(seconds=1)
    assert business_date(before) == date(2026, 12, 10)
    assert first_due(before) == date(2026, 12, 11)
    assert first_due(after) == date(2026, 12, 12)


@pytest.mark.parametrize('streak,success,updated,days', [
    (0, True, 1, 3), (1, True, 2, 7), (2, True, 3, 14), (3, True, 4, 30),
    (9, True, 10, 30), (9, False, 0, 1),
])
def test_review_intervals(streak, success, updated, days):
    today = date(2026, 12, 12)
    assert next_review(today, streak, success) == (updated, today + timedelta(days=days))


def test_pending_priority_dedup_quota_and_pause():
    today = date(2026, 12, 12)
    pending = ReviewCandidate(UUID(int=2), today - timedelta(days=1), True)
    new = ReviewCandidate(UUID(int=1), today, False)
    duplicate = ReviewCandidate(pending.question_id, today, False)
    future = ReviewCandidate(UUID(int=3), today + timedelta(days=1), True)
    candidates = [new, future, duplicate, pending]
    assert due_candidates(candidates, today, 1, False) == [pending]
    assert due_candidates(candidates, today, 2, False) == [pending, new]
    assert due_candidates(candidates, today, 0, False) == []
    assert due_candidates(candidates, today, 2, True) == []

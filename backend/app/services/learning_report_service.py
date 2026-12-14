from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select

from app.core.errors import AppError
from app.models.practice import AttemptRecord, QuestionVersion
from app.models.review import ReviewResult, ReviewTask
from app.services.review_schedule import SHANGHAI, business_date
from app.services.stats_service import overview


async def learning_report(db, user_id, now, start_date=None, end_date=None, page=1, size=20):
    end = end_date or business_date(now)
    if end == date.max or (start_date is None and end.toordinal() <= 29):
        raise AppError('VALIDATION_ERROR', '请选择有效日期', 422)
    start = start_date or end - timedelta(days=29)
    if start == date.min or start > end or (end - start).days >= 366:
        raise AppError('VALIDATION_ERROR', '报告范围应为1至366天', 422)
    after = datetime.combine(start, time.min, SHANGHAI).astimezone(UTC)
    before = datetime.combine(end + timedelta(days=1), time.min, SHANGHAI).astimezone(UTC)
    summary = await overview(db, user_id, now, start, end)
    # Rank across the entire history before filtering dates; another version of one question is a repeat.
    ranked = select(AttemptRecord.created_at, AttemptRecord.is_correct,
                    func.row_number().over(partition_by=QuestionVersion.question_id,
                        order_by=(AttemptRecord.created_at, AttemptRecord.id)).label('position')).join(
        QuestionVersion, QuestionVersion.id == AttemptRecord.question_version_id).where(
        AttemptRecord.user_id == user_id).subquery()
    rows = (await db.execute(select(ranked).where(
        ranked.c.created_at >= after, ranked.c.created_at < before))).all()
    days = {}
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        days[day] = {'date': day, 'attempt_count': 0, 'correct_count': 0,
                     'first_attempt_count': 0, 'first_correct_count': 0, 'review_completed_count': 0}
    total_correct = 0
    for created_at, correct, position in rows:
        # SQLite stores naive UTC; PostgreSQL returns timezone-aware timestamps.
        day = created_at.replace(tzinfo=UTC).astimezone(SHANGHAI).date() if created_at.tzinfo is None else created_at.astimezone(SHANGHAI).date()
        point = days[day]
        point['attempt_count'] += 1
        point['correct_count'] += int(correct)
        total_correct += int(correct)
        if position == 1:
            point['first_attempt_count'] += 1
            point['first_correct_count'] += int(correct)
    results_filter = (ReviewResult.user_id == user_id, ReviewResult.completed_date.between(start, end))
    completed_by_day = (await db.execute(select(ReviewResult.completed_date, func.count()).where(
        *results_filter).group_by(ReviewResult.completed_date))).all()
    for day, count in completed_by_day:
        days[day]['review_completed_count'] = count
    completed_total = sum(count for _, count in completed_by_day)
    details = (await db.execute(select(ReviewResult, ReviewTask).join(
        ReviewTask, (ReviewTask.id == ReviewResult.task_id) & (ReviewTask.user_id == user_id)).where(
        *results_filter).order_by(ReviewResult.created_at.desc(), ReviewResult.id.desc()).offset(
        (page - 1) * size).limit(size))).all()
    return {
        **summary, 'attempt_count': len(rows), 'correct_count': total_correct,
        'accuracy': total_correct / len(rows) if rows else None,
        'completed_in_range_count': completed_total, 'daily': list(days.values()),
        'review_details': [{'id': result.id, 'task_id': result.task_id,
            'kind': 'knowledge' if task.knowledge_point_id else 'vocabulary' if task.entry_id else 'question',
            'completed_date': result.completed_date, 'success': result.success,
            'self_rating': result.self_rating, 'next_due': result.next_due} for result, task in details],
        'page': page, 'size': size, 'detail_total': completed_total,
    }

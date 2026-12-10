from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import and_, func, select

from app.core.errors import AppError
from app.models.error_analysis import AnalysisLabel, ErrorAnalysis, ErrorTag
from app.models.practice import AttemptRecord, QuestionVersion
from app.models.review import ReviewAllocation, ReviewPlan, ReviewResult
from app.services.review_schedule import SHANGHAI, business_date

async def overview(db, user_id, now, start_date, end_date):
    end = end_date or business_date(now)
    if end == date.max or (start_date is None and end.toordinal() <= 29):
        raise AppError('VALIDATION_ERROR', '请选择有效的起止日期', 422)
    start = start_date or end - timedelta(days=29)
    if start > end:
        raise AppError('VALIDATION_ERROR', '请选择有效的起止日期', 422)
    after = datetime.combine(start, time.min, SHANGHAI).astimezone(UTC)
    before = datetime.combine(end + timedelta(days=1), time.min, SHANGHAI).astimezone(UTC)
    ordered = select(
        AttemptRecord.created_at, AttemptRecord.is_correct,
        func.row_number().over(partition_by=QuestionVersion.question_id,
                               order_by=(AttemptRecord.created_at, AttemptRecord.id)).label('position')
    ).join(QuestionVersion, QuestionVersion.id == AttemptRecord.question_version_id).where(
        AttemptRecord.user_id == user_id
    ).subquery()
    first, correct, repeat = (await db.execute(select(
        func.count().filter(ordered.c.position == 1),
        func.count().filter(ordered.c.position == 1, ordered.c.is_correct),
        func.count().filter(ordered.c.position > 1),
    ).where(ordered.c.created_at >= after, ordered.c.created_at < before))).one()

    tags = await db.execute(select(
        ErrorTag.code, ErrorTag.name, func.count(), func.count().filter(AnalysisLabel.is_primary)
    ).join(AnalysisLabel, AnalysisLabel.tag_id == ErrorTag.id).join(
        ErrorAnalysis, ErrorAnalysis.id == AnalysisLabel.analysis_id
    ).join(AttemptRecord, AttemptRecord.id == ErrorAnalysis.attempt_id).where(
        AnalysisLabel.user_id == user_id, ErrorAnalysis.user_id == user_id,
        AttemptRecord.user_id == user_id, ErrorAnalysis.is_current, ErrorAnalysis.status == 'confirmed',
        AttemptRecord.created_at >= after, AttemptRecord.created_at < before
    ).group_by(ErrorTag.code, ErrorTag.name).order_by(ErrorTag.code))

    assigned, completed = (await db.execute(select(
        func.count(), func.count(ReviewResult.id)
    ).select_from(ReviewAllocation).join(
        ReviewPlan, ReviewPlan.id == ReviewAllocation.plan_id
    ).outerjoin(ReviewResult, and_(
        ReviewResult.task_id == ReviewAllocation.task_id, ReviewResult.completed_date == ReviewPlan.plan_date
    )).where(ReviewPlan.user_id == user_id, ReviewAllocation.user_id == user_id,
             ReviewPlan.plan_date.between(start, end)))).one()
    return {
        'start_date': start, 'end_date': end, 'first_attempt_count': first, 'first_correct_count': correct,
        'first_accuracy': correct / first if first else None, 'repeat_attempt_count': repeat,
        'error_tags': [{'code': code, 'name': name, 'count': count, 'primary_count': primary,
                        'secondary_count': count - primary} for code, name, count, primary in tags],
        'review_assigned_count': assigned, 'review_completed_count': completed,
        'review_completion_rate': completed / assigned if assigned else None,
    }

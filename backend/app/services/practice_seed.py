import hashlib
import secrets
from pathlib import Path

from app.core.config import get_settings
from app.core.security import hash_password
from app.core.time import utcnow
from app.demo_questions import QUESTIONS, demo_id
from app.models.document import SourceDocument, DocumentVersion
from app.models.practice import Question, QuestionVersion
from app.models.user import UserProfile
from app.services.grading_service import GradingService


async def seed_practice(db):
    """Local-only fixture import. Never overwrite existing questions or grant access to a real user."""
    for item in QUESTIONS:
        GradingService.validate_question(item['type'], item['options'], item['answer'])
    reviewer_id = demo_id('reviewer')
    if await db.get(UserProfile, reviewer_id) is None:
        db.add(UserProfile(id=reviewer_id, username='demo_reviewer_' + reviewer_id.hex[:12],
            password_hash=hash_password(secrets.token_urlsafe(40)), display_name='演示内容导入主体',
            role='reviewer', status='disabled', daily_limit=20, paused=False))
        await db.flush()
    source_id, source_version_id = demo_id('source'), demo_id('source_version:1')
    source_text = '\n\n'.join(item['title'] + '\n' + item['stem'] + '\n' + item['explanation'] for item in QUESTIONS)
    key = 'demo/practice-original-v1.txt'
    path = Path(get_settings().storage_dir).resolve() / key
    if await db.get(SourceDocument, source_id) is None:
        db.add(SourceDocument(id=source_id, owner_id=reviewer_id, title='项目组原创专项练习演示集V1',
            source_ref='项目组自编，非ETS官方题库', license_note='项目组原创，仅用于学习及项目演示',
            visibility='public', status='published'))
        await db.flush()
    if await db.get(DocumentVersion, source_version_id) is None:
        db.add(DocumentVersion(id=source_version_id, document_id=source_id, version=1,
            file_hash=hashlib.sha256(source_text.encode('utf-8')).hexdigest(), storage_key=key,
            format='txt', parse_status='ready'))
        await db.flush()
    added = 0
    for item in QUESTIONS:
        question_id, version_id = demo_id(item['code']), demo_id(item['code'] + ':1')
        if await db.get(Question, question_id) is None:
            db.add(Question(id=question_id, title=item['title'], active=True))
            await db.flush()
        if await db.get(QuestionVersion, version_id) is None:
            db.add(QuestionVersion(id=version_id, question_id=question_id, version=1,
                document_version_id=source_version_id, type=item['type'], stem=item['stem'],
                options=item['options'], answer_key=item['answer'], explanation=item['explanation'],
                review_status='approved', reviewer_id=reviewer_id, reviewed_at=utcnow()))
            added += 1
    # Stable IDs make reruns idempotent. These seed records are explicitly demo approval records.
    await db.commit()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source_text, encoding='utf-8')
    return added

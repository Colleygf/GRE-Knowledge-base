import hashlib
import secrets
from pathlib import Path

from app.core.config import get_settings
from app.core.security import hash_password
from app.core.time import utcnow
from app.demo_vocabulary import RELATIONS, WORDS, vocabulary_id
from app.models.document import DocumentVersion, KnowledgeChunk, SourceDocument
from app.models.user import UserProfile
from app.models.vocabulary import VocabularyEntry, VocabularyRelation


async def seed_vocabulary(db):
    """Explicit demo approval only. Stable IDs; never overwrite existing content or user progress."""
    reviewer = vocabulary_id('reviewer')
    if await db.get(UserProfile, reviewer) is None:
        db.add(UserProfile(id=reviewer, username='vocab_demo_' + reviewer.hex[:12],
            display_name='词汇演示导入主体', password_hash=hash_password(secrets.token_urlsafe(40)),
            role='reviewer', status='disabled'))
        await db.flush()
    source, version = vocabulary_id('source'), vocabulary_id('source:1')
    content = '\n\n'.join(f'{lemma} ({pos}) [{key}]\n{definition}\n{note}\n{example}'
                          for key, lemma, pos, definition, note, example in WORDS)
    key = 'demo/vocabulary-original-v1.txt'
    path = Path(get_settings().storage_dir).resolve() / key
    # Write before commit, so a filesystem failure does not leave a ready source with no file.
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    if await db.get(SourceDocument, source) is None:
        db.add(SourceDocument(id=source, owner_id=reviewer, title='项目组原创词汇教学样例V1',
            source_ref='项目组自编释义与例句，非ETS官方内容', license_note='仅用于学习及项目演示',
            visibility='public', status='published'))
        await db.flush()
    if await db.get(DocumentVersion, version) is None:
        db.add(DocumentVersion(id=version, document_id=source, version=1, format='txt', parse_status='ready',
            file_hash=hashlib.sha256(content.encode('utf-8')).hexdigest(), storage_key=key))
        await db.flush()
    added = 0
    for sense, lemma, pos, definition, note, example in WORDS:
        if await db.get(VocabularyEntry, vocabulary_id(sense)) is None:
            db.add(VocabularyEntry(id=vocabulary_id(sense), document_version_id=version, lemma=lemma,
                sense_key=sense, part_of_speech=pos, definition=definition, explanation=note, example=example,
                review_status='approved', reviewer_id=reviewer, reviewed_at=utcnow()))
            added += 1
    await db.flush()
    for left, right, kind in RELATIONS:
        relation_id = vocabulary_id(f'{left}:{kind}:{right}')
        if await db.get(VocabularyRelation, relation_id) is None:
            db.add(VocabularyRelation(id=relation_id, from_entry_id=vocabulary_id(left),
                                      to_entry_id=vocabulary_id(right), relation_type=kind))
    if await db.get(KnowledgeChunk, vocabulary_id('chunk:1')) is None:
        db.add(KnowledgeChunk(id=vocabulary_id('chunk:1'), document_version_id=version, content=content,
                             locator={'paragraph':1, 'start':0, 'end':len(content)}, index_status='pending'))
    await db.commit()
    return added

import re

from sqlalchemy import Text, cast, or_, select

from app.core.errors import AppError
from app.core.time import utcnow
from app.models.document import DocumentVersion
from app.models.practice import AttemptRecord, Question, QuestionVersion
from app.repositories.user_lock import lock_active_user
from app.models.vocabulary import UserVocabulary, VocabularyEntry, VocabularyRelation
from app.repositories.vocabulary_repo import VocabularyRepository


class VocabularyService:
    def __init__(self, db):
        self.db = db
        self.repo = VocabularyRepository(db)

    @staticmethod
    def serialize(row):
        entry, version, source, state = row
        return dict(id=entry.id, lemma=entry.lemma, part_of_speech=entry.part_of_speech,
                    sense_key=entry.sense_key, definition=entry.definition, explanation=entry.explanation,
                    example=entry.example, document_id=source.id, document_version_id=version.id,
                    source_title=source.title, source_ref=source.source_ref, version=version.version,
                    bookmarked=state.bookmarked if state else False,
                    mastery=state.mastery if state else 'learning')

    async def catalog(self, user_id, q, bookmarked, mastery, page, size):
        stmt = self.repo.visible(user_id)
        # Saved/state-filtered lists retain old senses; the main catalog uses the latest ready source version.
        latest = self.repo.latest()
        stmt = stmt.join(latest, latest.c.document_id == DocumentVersion.document_id)
        if bookmarked or mastery is not None:
            stmt = stmt.where(or_(latest.c.version == DocumentVersion.version, UserVocabulary.id.is_not(None)))
        else:
            stmt = stmt.where(latest.c.version == DocumentVersion.version)
        if q:
            stmt = stmt.where(or_(VocabularyEntry.lemma.icontains(q, autoescape=True),
                                  VocabularyEntry.definition.icontains(q, autoescape=True)))
        if bookmarked:
            stmt = stmt.where(UserVocabulary.bookmarked.is_(True))
        if mastery == 'mastered':
            stmt = stmt.where(UserVocabulary.mastery == 'mastered')
        elif mastery == 'learning':
            stmt = stmt.where(or_(UserVocabulary.mastery == 'learning', UserVocabulary.id.is_(None)))
        rows = (await self.db.execute(stmt.order_by(VocabularyEntry.lemma, DocumentVersion.version.desc(),
                         VocabularyEntry.sense_key, VocabularyEntry.id).offset((page-1)*size).limit(size))).all()
        return [self.serialize(row) for row in rows]

    async def detail(self, user_id, entry_id):
        row = await self.repo.entry(user_id, entry_id)
        if row is None:
            raise AppError('VOCABULARY_UNAVAILABLE', '词汇不存在或来源已不可访问', 404)
        result = self.serialize(row)
        entry, version, _, _ = row
        latest = await self.db.scalar(select(DocumentVersion.version).where(
            DocumentVersion.document_id == version.document_id, DocumentVersion.parse_status == 'ready'
        ).order_by(DocumentVersion.version.desc()).limit(1))
        result['historical'] = latest != version.version
        senses = (await self.db.execute(self.repo.visible(user_id).where(
            VocabularyEntry.document_version_id == version.id, VocabularyEntry.lemma == entry.lemma
        ).order_by(VocabularyEntry.sense_key))).all()
        result['senses'] = [self.serialize(sense) for sense in senses]
        links = (await self.db.scalars(select(VocabularyRelation).where(or_(
            VocabularyRelation.from_entry_id == entry_id, VocabularyRelation.to_entry_id == entry_id)
        ).order_by(VocabularyRelation.relation_type, VocabularyRelation.id))).all()
        targets = {link.to_entry_id if link.from_entry_id == entry_id else link.from_entry_id for link in links}
        visible = (await self.db.execute(self.repo.visible(user_id).where(VocabularyEntry.id.in_(targets)))).all() if targets else []
        available = {item[0].id: self.serialize(item) for item in visible}
        result['relations'] = []
        seen = set()
        for link in links:
            target = link.to_entry_id if link.from_entry_id == entry_id else link.from_entry_id
            key = (target, link.relation_type)
            if target in available and key not in seen:
                result['relations'].append(dict(type=link.relation_type, entry=available[target]))
                seen.add(key)
        pairs = [item['entry']['lemma'] for item in result['relations'] if item['type'] == 'confusable']
        result['related_attempts'] = await self.related_attempts(user_id, [entry.lemma, *pairs]) if pairs else []
        return result

    async def related_attempts(self, user_id, lemmas):
        lemmas = list(dict.fromkeys(word.casefold() for word in lemmas))
        pattern = re.compile(r'(?<![A-Za-z0-9_])(?:' + '|'.join(map(re.escape, lemmas)) +
                             r')(?![A-Za-z0-9_])', re.IGNORECASE | re.ASCII)
        fields = (AttemptRecord.reasoning, QuestionVersion.stem, cast(QuestionVersion.options, Text))
        query = select(AttemptRecord.id, AttemptRecord.reasoning, AttemptRecord.selected_answers,
                       QuestionVersion.stem, QuestionVersion.options, QuestionVersion.type, Question.title).join(
            QuestionVersion, QuestionVersion.id == AttemptRecord.question_version_id).join(
            Question, Question.id == QuestionVersion.question_id).where(
            AttemptRecord.user_id == user_id, AttemptRecord.is_correct.is_(False),
            or_(*(field.icontains(word, autoescape=True) for word in lemmas for field in fields))
        ).order_by(AttemptRecord.created_at.desc(), AttemptRecord.id)
        matches = []
        rows = await self.db.stream(query)
        try:
            async for attempt_id, reasoning, answers, stem, options, kind, title in rows:
                groups = [options[0]] * len(answers) if kind == 'SE' else options
                selected = [group[index] for group, index in zip(groups, answers)
                            if type(index) is int and 0 <= index < len(group)]
                words = sorted({word.lower() for word in pattern.findall(' '.join([stem, reasoning or '', *selected]))})
                if words:
                    matches.append({'id':attempt_id, 'title':title, 'matched_terms':words})
                    if len(matches) == 5:
                        break
        finally:
            await rows.close()
        return matches

    async def patch(self, user_id, entry_id, cmd):
        # Serialize all writes for this user, including first insert; avoid a racy read-then-insert.
        await lock_active_user(self.db, user_id)
        row = await self.repo.entry(user_id, entry_id, lock=True)
        if row is None:
            raise AppError('VOCABULARY_UNAVAILABLE', '词汇不存在或来源已不可访问', 404)
        state = row[3]
        changed = state is None
        if state is None:
            state = UserVocabulary(user_id=user_id, entry_id=entry_id, bookmarked=False, mastery='learning')
            self.db.add(state)
        for field in cmd.model_fields_set:
            changed = changed or getattr(state, field) != getattr(cmd, field)
            setattr(state, field, getattr(cmd, field))
        if changed:
            state.updated_at = utcnow()
        await self.db.commit()
        return await self.detail(user_id, entry_id)

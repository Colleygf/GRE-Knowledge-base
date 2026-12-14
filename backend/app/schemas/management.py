from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator

class StrictCommand(BaseModel):
    model_config=ConfigDict(extra='forbid', str_strip_whitespace=True)
class RolePatch(StrictCommand):
    role: Literal['learner','reviewer','admin']
    status: Literal['active','disabled']
class SourceCreate(StrictCommand):
    title: str=Field(min_length=1,max_length=200)
    source_ref: str=Field(min_length=1,max_length=2000)
    license_note: str=Field(min_length=1,max_length=2000)
    text: str=Field(min_length=1,max_length=200000)
class SourceVersionCreate(StrictCommand):
    text: str=Field(min_length=1,max_length=200000)
class RelationInput(StrictCommand):
    entry_id: UUID
    type: Literal['synonym','antonym','confusable']
class VocabularyDraft(StrictCommand):
    document_version_id: UUID
    lemma: str=Field(min_length=1,max_length=100)
    part_of_speech: str=Field(min_length=1,max_length=30)
    sense_key: str=Field(min_length=1,max_length=100)
    definition: str=Field(min_length=1,max_length=5000)
    explanation: str=Field(default='',max_length=5000)
    example: str=Field(default='',max_length=5000)
    relations: list[RelationInput]=Field(default_factory=list,max_length=30)
class QuestionDraft(StrictCommand):
    document_version_id: UUID
    question_id: UUID | None=None
    title: str=Field(min_length=1,max_length=200)
    type: Literal['TC','SE']
    difficulty: int | None=Field(default=None,ge=1,le=5,strict=True)
    stem: str=Field(min_length=1,max_length=20000)
    options: list[list[str]]=Field(min_length=1,max_length=3)
    answer_key: list[int]=Field(min_length=1,max_length=3)
    explanation: str=Field(min_length=1,max_length=20000)
    knowledge_point_ids: list[UUID]=Field(default_factory=list,max_length=30)
    @field_validator('answer_key',mode='before')
    @classmethod
    def integer_only(cls,value):
        if not isinstance(value,list) or any(type(x) is not int for x in value): raise ValueError('答案序号必须为整数')
        return value
class ContentAction(StrictCommand):
    expected_revision: int=Field(ge=1)
    note: str=Field(default='',max_length=500)
class PolicyPatch(StrictCommand):
    expected_version: int=Field(ge=0)
    value: object
class TagCreate(StrictCommand):
    code: str=Field(min_length=1,max_length=40,pattern=r'^[A-Z0-9_-]+$')
    name: str=Field(min_length=1,max_length=60)
class TagPatch(StrictCommand):
    active: bool
class KnowledgeDraft(StrictCommand):
    chunk_id: UUID
    name: str=Field(min_length=1,max_length=150)
    description: str=Field(min_length=1,max_length=5000)


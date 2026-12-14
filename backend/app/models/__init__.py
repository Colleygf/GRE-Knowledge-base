from app.models.auth import AuthSession
from app.models.user import UserProfile
from app.models.document import SourceDocument, DocumentVersion, KnowledgeChunk
from app.models.practice import Question, QuestionVersion, AttemptRecord, QuestionBookmark
from app.models.error_analysis import AnalysisLabel, ErrorAnalysis, ErrorTag
from app.models.review import ReviewAllocation, ReviewPlan, ReviewResult, ReviewTask
from app.models.document_parse import DocumentParseJob
from app.models.qa import QARecord, QAScope, QACitation
from app.models.vocabulary import VocabularyEntry, VocabularyRelation, UserVocabulary

__all__ = [
    'AuthSession', 'UserProfile', 'SourceDocument', 'DocumentVersion', 'KnowledgeChunk',
    'Question', 'QuestionVersion', 'AttemptRecord', 'QuestionBookmark',
    'AnalysisLabel', 'ErrorAnalysis', 'ErrorTag',
    'ReviewAllocation', 'ReviewPlan', 'ReviewResult', 'ReviewTask',
    'DocumentParseJob',
    'QARecord', 'QAScope', 'QACitation',
    'VocabularyEntry', 'VocabularyRelation', 'UserVocabulary',
]

from uuid import UUID
from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.models.practice import json_type


class DocumentLabels(Base):
    __tablename__ = 'document_labels'
    document_id: Mapped[UUID] = mapped_column(ForeignKey('source_document.id'), primary_key=True)
    labels: Mapped[dict] = mapped_column(json_type, default=dict)

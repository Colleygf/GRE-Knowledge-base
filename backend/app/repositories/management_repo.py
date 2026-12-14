from sqlalchemy import select
from app.models.document import SourceDocument, DocumentVersion
from app.models.management import ContentWorkflow

class ManagementRepository:
    def __init__(self,db): self.db=db
    async def workflow(self,kind,target_id):
        return await self.db.scalar(select(ContentWorkflow).where(ContentWorkflow.kind==kind,
            ContentWorkflow.target_id==target_id).with_for_update())
    async def public_version(self,version_id):
        return (await self.db.execute(select(DocumentVersion,SourceDocument).join(SourceDocument,
            DocumentVersion.document_id==SourceDocument.id).where(DocumentVersion.id==version_id,
            SourceDocument.visibility=='public',SourceDocument.owner_id.is_(None),SourceDocument.status!='deleted'))).first()

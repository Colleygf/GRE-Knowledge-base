"""Governance reflects the deployed schema, including additive feature tables."""
from sqlalchemy import MetaData

class DataGovernanceRepository:
    def __init__(self, db):
        self.db = db

    async def tables(self):
        conn = await self.db.connection()
        if conn.dialect.name == 'sqlite':
            from app.db.base import Base
            return {table.name: table for table in Base.metadata.tables.values()}
        metadata = MetaData()
        schema = 'gre' if conn.dialect.name == 'postgresql' else None
        await conn.run_sync(lambda sync: metadata.reflect(sync, schema=schema))
        return {table.name: table for table in metadata.tables.values()}

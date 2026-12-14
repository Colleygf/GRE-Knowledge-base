"""Run at least hourly. Exit nonzero on any unverified journal or purge failure."""
import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db.session import SessionLocal
from app.services.data_governance_service import DataGovernanceService

async def main():
    async with SessionLocal() as db:
        service = DataGovernanceService(db)
        replayed = await service.replay()
        expired = await service.cleanup_expired()
        print(f'Cleanup completed: deletion intents={replayed}; expired exports={expired}')

if __name__ == '__main__':
    asyncio.run(main())

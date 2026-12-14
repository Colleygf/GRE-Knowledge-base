"""Run explicitly from backend: python scripts/seed_vocabulary.py. Not a real review workflow."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import SessionLocal, engine
from app.services.vocabulary_seed import seed_vocabulary


async def main():
    try:
        async with SessionLocal() as db:
            added = await seed_vocabulary(db)
        print(f'Added {added} original demo vocabulary senses; existing records preserved. Demo approval only.')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())

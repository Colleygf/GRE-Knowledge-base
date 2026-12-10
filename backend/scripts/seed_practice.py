"""Import ten original demo questions into the existing PostgreSQL schema (rerun-safe)."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import SessionLocal, engine
from app.services.practice_seed import seed_practice


async def main():
    try:
        async with SessionLocal() as db:
            count = await seed_practice(db)
        print(f'Practice demo import complete: {count} new versions; 10 original questions in seed set.')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())

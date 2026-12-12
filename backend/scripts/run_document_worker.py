"""Persistent PDF/DOCX queue Worker. Run from backend; Ctrl+C stops this process."""
import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text
from app.db.session import SessionLocal, engine
from app.services.document_parse_service import DocumentParseService


async def main(once=False, check=False):
    try:
        async with SessionLocal() as db:
            await db.execute(text('SELECT version_id FROM document_parse_job LIMIT 1'))
        if check:
            import pypdf
            import docx
            print('Document parser dependencies and migration 003 are ready.')
            return
        worker = DocumentParseService(SessionLocal)
        while True:
            processed = await worker.process_once()
            if once:
                return
            if not processed:
                await asyncio.sleep(2)
    finally:
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--once', action='store_true', help='Process at most one task, then exit')
    parser.add_argument('--check', action='store_true', help='Check dependencies and migration 003')
    args = parser.parse_args()
    try:
        asyncio.run(main(args.once, args.check))
    except KeyboardInterrupt:
        pass

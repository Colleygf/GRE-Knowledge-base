"""Hourly erasure/expiry cleanup and daily seven-day-retention backups."""
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cleanup_data import main as cleanup
from backup_data import backup

async def main():
    last_backup = None
    while True:
        # Exceptions deliberately fail the container; supervisor/monitor must alert.
        await cleanup()
        today = datetime.now(timezone.utc).date()
        if today != last_backup:
            await asyncio.to_thread(backup, '/srv/backups')
            last_backup = today
        await asyncio.sleep(3600)

if __name__ == '__main__':
    asyncio.run(main())

"""Opt-in upgrade drill: database must contain only original SQL + 002 + 003."""
import os
from pathlib import Path
from uuid import uuid4
import pytest
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine
from app.core.config import get_settings

URL = os.environ.get('GRE_UPGRADE_TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not URL, reason='Dedicated original+002+003 PostgreSQL upgrade database required')

async def test_pg_backup_first_upgrade_preserves_all_original_columns(tmp_path, monkeypatch):
    assert URL and '_test_' in URL
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    from upgrade_database import upgrade, installation
    from pydantic import SecretStr
    settings = get_settings()
    monkeypatch.setattr(settings, 'database_url', URL)
    monkeypatch.setattr(settings, 'storage_dir', str(tmp_path / 'attachments'))
    monkeypatch.setattr(settings, 'governance_dir', str(tmp_path / 'independent-journal'))
    monkeypatch.setattr(settings, 'deletion_ledger_key', SecretStr('independent-upgrade-test-journal-key-0042'))
    engine = create_async_engine(URL, connect_args={'server_settings': {'search_path':'gre,public'}})
    user_id = uuid4()
    async def snapshot(conn, columns):
        return {table: sorted(repr(tuple(row)) for row in (await conn.execute(text('SELECT ' + ','.join('"'+c+'"' for c in names) + ' FROM gre."' + table + '"'))).all()) for table,names in columns.items()}
    try:
        async with engine.begin() as conn:
            await conn.execute(text("INSERT INTO gre.user_profile(id,username,password_hash,display_name) VALUES(:id,:name,'test-hash','原昵称保持')"), {'id':user_id,'name':'upg_'+uuid4().hex[:10]})
        async with engine.connect() as conn:
            columns = await conn.run_sync(lambda sync:{table:[item['name'] for item in inspect(sync).get_columns(table,schema='gre')] for table in inspect(sync).get_table_names(schema='gre')})
            before = await snapshot(conn,columns)
        pending = await upgrade(apply=False)
        assert pending == ['004_management_delivery.sql','005_data_governance.sql','006_learning_preferences.sql','007_review_policy_snapshot.sql','008_question_difficulty.sql','009_document_labels.sql','010_qa_source_metadata.sql','011_model_call_metadata.sql','012_review_reminder.sql']
        backup_root = tmp_path / 'explicit-backup-directory'
        assert not backup_root.exists()
        await upgrade(apply=True,backup_dir=backup_root)
        assert len(list(backup_root.glob('gre-backup-*/manifest.json'))) == 1
        async with engine.connect() as conn:
            assert before == await snapshot(conn,columns)
        assert await upgrade(apply=False) == []
        # The new table alone without its required index is a partial installation
        # on an independent transaction; this validates refusal without changing it.
        async with engine.connect() as conn:
            from unittest.mock import Mock
            actual = inspect
            def verify(sync):
                inspector = inspect(sync)
                proxy = Mock(wraps=inspector)
                original = inspector.get_indexes
                def indexes(table, schema=None):
                    found = original(table,schema=schema)
                    return [item for item in found if item['name'] != 'data_job_export_expiry']
                proxy.get_indexes = indexes
                with pytest.raises(RuntimeError,match='Partially installed'):
                    installation(proxy)
            await conn.run_sync(verify)
    finally:
        await engine.dispose()

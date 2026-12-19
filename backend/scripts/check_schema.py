"""Read-only deployment preflight. Never runs initialization or migrations."""
import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import inspect
from app.db.session import engine

REQUIRED = {
    'review_allocation': {'user_id','plan_id','task_id'},
    'review_reminder': {'user_id','business_date','created_at'},
    'document_parse_job': {'version_id','attempts','lease_token','lease_until'},
    'content_workflow': {'target_id','state','revision','author_id','reviewer_id'},
    'runtime_quota_reservation': {'user_id','feature','request_key','usage_date','call_metadata'},
    'config_version': {'config_key','settings','actor_id'},
    'data_job': {'user_id','kind','status','expires_at'},
    'deletion_ledger': {'subject_hash','scope_ref','purge_deadline','purged_at'},
    'learner_preferences': {'user_id','target_score','weak_points'},
    'review_task': {'knowledge_point_id','intervals_snapshot'},
    'question_version': {'difficulty'},
    'document_labels': {'document_id','labels'},
    'qa_scope': {'source_title','source_ref'},
    'error_analysis': {'disposition_reason'},
    'source_document': {'metadata_history'},
}

async def check(database_engine=None):
    missing = []
    selected_engine = database_engine or engine
    try:
        async with selected_engine.connect() as conn:
            def verify(sync):
                inspector = inspect(sync)
                schema = 'gre' if sync.dialect.name == 'postgresql' else None
                tables = set(inspector.get_table_names(schema=schema))
                for table, required in REQUIRED.items():
                    if table not in tables:
                        missing.append(table)
                    else:
                        columns = {item['name'] for item in inspector.get_columns(table, schema=schema)}
                        missing.extend(table + '.' + column for column in sorted(required - columns))
            await conn.run_sync(verify)
    finally:
        if database_engine is None:
            await engine.dispose()
    if missing:
        raise SystemExit('Database upgrade required (002..012): ' + ', '.join(missing) + '. Apply incremental migrations after backup; do not rerun 01_schema.sql.')
    print('Schema preflight passed: migrations 002..012 required tables/columns present (read only).')

if __name__ == '__main__':
    asyncio.run(check())

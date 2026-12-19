"""Back up, then apply missing incremental migrations to an existing GRE schema.

Default --check is read only. Applying requires --apply --backup-dir EXPLICIT_PATH.
Stop API/Workers before applying. No initialization, DROP, rollback, or overwrite.
If any migration fails, preserve the backup and restore it into a NEW database via
restore_data.py using the CURRENT external deletion journal before exposing it.
"""
import argparse
import asyncio
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine
from app.core.config import get_settings
from backup_data import backup
from ops_common import pg_run

MIGRATIONS = [
 '002_review_allocations.sql', '003_document_parse_jobs.sql', '004_management_delivery.sql',
 '005_data_governance.sql', '006_learning_preferences.sql', '007_review_policy_snapshot.sql',
 '008_question_difficulty.sql', '009_document_labels.sql', '010_qa_source_metadata.sql',
 '011_model_call_metadata.sql', '012_review_reminder.sql',
]
ORIGINAL = set('user_profile auth_session source_document document_version knowledge_chunk knowledge_point vocabulary_entry vocabulary_relation user_vocabulary question question_version question_knowledge attempt_record question_bookmark error_tag error_analysis analysis_label error_knowledge review_plan review_task review_result qa_record qa_scope qa_citation config_version feedback_ticket data_job deletion_ledger audit_event'.split())

def installation(inspector):
    schema = 'gre'
    tables = set(inspector.get_table_names(schema=schema))
    if not ORIGINAL <= tables:
        raise RuntimeError('Original GRE schema is absent/incomplete; this tool never runs 01_schema.sql')
    def columns(table):
        return {column['name']: column for column in inspector.get_columns(table, schema=schema)}
    def index(table, name):
        expected = {
          'review_allocation_task': (['task_id'],False), 'review_result_unique_attempt': (['attempt_id'],True),
          'document_parse_job_available': (['available_at'],False), 'content_workflow_target_id_idx': (['target_id'],False),
          'runtime_quota_user_idx': (['user_id'],False), 'runtime_quota_day_idx': (['user_id','feature','usage_date'],False),
          'data_job_export_expiry': (['expires_at'],False), 'deletion_ledger_pending': (['purge_deadline'],False),
        }
        found = next((item for item in inspector.get_indexes(table,schema=schema) if item['name']==name),None)
        if found is None:
            return False
        wanted, unique = expected[name]
        if found['column_names'] != wanted or bool(found['unique']) != unique:
            raise RuntimeError('Partially installed migration: unexpected index definition '+name)
        if name in {'review_result_unique_attempt','data_job_export_expiry','deletion_ledger_pending'} and not found.get('dialect_options',{}).get('postgresql_where'):
            raise RuntimeError('Partially installed migration: partial-index predicate absent '+name)
        return True
    def constraint(table, name):
        return name in {item['name'] for item in inspector.get_check_constraints(table, schema=schema)}
    def table_marker(table, required, *, uuid_columns=(), json_columns=()):
        if table not in tables:
            return False
        cols = columns(table)
        if not set(required) <= set(cols):
            raise RuntimeError('Partially installed migration: unexpected columns in ' + table)
        for name in uuid_columns:
            if cols[name]['type'].__class__.__name__.upper() != 'UUID':
                raise RuntimeError('Partially installed migration: unexpected UUID type in ' + table)
        for name in json_columns:
            if cols[name]['type'].__class__.__name__.upper() != 'JSONB':
                raise RuntimeError('Partially installed migration: unexpected JSONB type in ' + table)
        primary = {'review_allocation':['plan_id','task_id'], 'document_parse_job':['version_id'],
                   'content_workflow':['id'],'runtime_quota_reservation':['id'],
                   'learner_preferences':['user_id'],'document_labels':['document_id']}[table]
        if inspector.get_pk_constraint(table,schema=schema)['constrained_columns'] != primary:
            raise RuntimeError('Partially installed migration: unexpected primary key in ' + table)
        optional = {'author_id','reviewer_id','review_note','reviewed_at','lease_token','lease_until','target_score'}
        for name in required:
            if cols[name]['nullable'] != (name in optional):
                raise RuntimeError('Partially installed migration: unexpected nullable column '+table+'.'+name)
            if name in {'attempts','revision','target_score'} and cols[name]['type'].__class__.__name__.upper() != 'INTEGER':
                raise RuntimeError('Partially installed migration: unexpected integer column '+table+'.'+name)
        return True
    flags = [
      [table_marker('review_allocation', ['user_id','plan_id','task_id'], uuid_columns=['user_id','plan_id','task_id']),
       'review_allocation' in tables and index('review_allocation','review_allocation_task'), index('review_result','review_result_unique_attempt')],
      [table_marker('document_parse_job',['version_id','attempts','available_at','lease_until','lease_token'],uuid_columns=['version_id','lease_token']),
       'document_parse_job' in tables and index('document_parse_job','document_parse_job_available')],
      [table_marker('content_workflow',['id','kind','target_id','author_id','state','revision','reviewer_id','review_note','reviewed_at','updated_at','created_at'],uuid_columns=['id','target_id','author_id','reviewer_id']),
       table_marker('runtime_quota_reservation',['id','user_id','feature','request_key','usage_date','created_at'],uuid_columns=['id','user_id']),
       columns('config_version')['actor_id']['nullable'],
       'content_workflow' in tables and index('content_workflow','content_workflow_target_id_idx'),
       'runtime_quota_reservation' in tables and index('runtime_quota_reservation','runtime_quota_user_idx'),
       'runtime_quota_reservation' in tables and index('runtime_quota_reservation','runtime_quota_day_idx')],
      [index('data_job','data_job_export_expiry'), index('deletion_ledger','deletion_ledger_pending')],
      [table_marker('learner_preferences',['user_id','target_score','weak_points','updated_at'],uuid_columns=['user_id'])],
      ['intervals_snapshot' in columns('review_task'), constraint('review_task','review_interval_snapshot_array')],
      ['difficulty' in columns('question_version'), constraint('question_version','question_version_difficulty_range')],
      [table_marker('document_labels',['document_id','labels'],uuid_columns=['document_id'],json_columns=['labels'])],
      [*[name in columns('qa_scope') for name in ('source_title', 'source_ref')],
       'disposition_reason' in columns('error_analysis'), 'metadata_history' in columns('source_document')],
      ['runtime_quota_reservation' in tables and 'call_metadata' in columns('runtime_quota_reservation'),
       'runtime_quota_reservation' in tables and constraint(
           'runtime_quota_reservation', 'runtime_quota_call_metadata_object')],
      ['review_reminder' in tables and {'user_id','business_date','created_at'} <= set(columns('review_reminder')),
       'review_reminder' in tables and inspector.get_pk_constraint('review_reminder', schema=schema)
           ['constrained_columns'] == ['user_id','business_date']],
    ]
    status = []
    gap = False
    for filename, markers in zip(MIGRATIONS, flags):
        if any(markers) and not all(markers):
            raise RuntimeError('Partially installed migration: ' + filename + '; inspect and recover before upgrading')
        done = all(markers)
        if done and gap:
            raise RuntimeError('Non-contiguous migration installation: ' + filename + '; manual review required')
        gap |= not done
        status.append((filename, done))
    if 'intervals_snapshot' in columns('review_task'):
        col = columns('review_task')['intervals_snapshot']
        if col['nullable'] or col['type'].__class__.__name__.upper() != 'JSONB':
            raise RuntimeError('Invalid review interval snapshot column')
    return status

async def upgrade(*, apply=False, backup_dir=None):
    if apply and not backup_dir:
        raise ValueError('--apply requires an explicit --backup-dir')
    url = get_settings().database_url
    if not url.startswith('postgresql+asyncpg://'):
        raise ValueError('Only PostgreSQL asyncpg databases can be upgraded')
    admin = get_settings().ops_admin_database_url.get_secret_value()
    if apply and admin:
        runtime_parts, admin_parts = urlsplit(url), urlsplit(admin)
        if runtime_parts.hostname != admin_parts.hostname or (runtime_parts.port or 5432) != (admin_parts.port or 5432):
            raise ValueError('Maintenance role must connect to the same database server')
        url = urlunsplit(admin_parts._replace(scheme='postgresql+asyncpg', path=runtime_parts.path))
    engine = create_async_engine(url, connect_args={'server_settings': {'search_path':'gre,public'}})
    try:
        async with engine.connect() as conn:
            if apply:
                await conn.execute(text('SELECT pg_advisory_lock(741206)'))
            status = await conn.run_sync(lambda sync: installation(inspect(sync)))
            pending = [filename for filename, done in status if not done]
            print('Pending migrations: ' + (', '.join(pending) if pending else 'none'))
            if not apply or not pending:
                return pending
            # Backup directory is mandatory and operator-chosen. backup_data only
            # prunes its own gre-backup-* sets under its existing seven-day policy.
            saved = await asyncio.to_thread(backup, backup_dir)
            print('Verified backup created: ' + saved.name)
            for filename in pending:
                source = Path(__file__).resolve().parents[1] / 'migrations' / filename
                if not source.is_file():
                    raise RuntimeError('Migration file missing: ' + filename)
                await asyncio.to_thread(pg_run, 'psql', url, ['--set','ON_ERROR_STOP=1','--file',str(source)])
                print('Applied: ' + filename)
            final = await conn.run_sync(lambda sync: installation(inspect(sync)))
            if not all(done for _,done in final):
                raise RuntimeError('Post-upgrade verification failed; restore backup into a NEW database')
        # Existing preflight is read only; it checks all feature tables/columns.
        from check_schema import check
        await check(engine)
        return pending
    finally:
        await engine.dispose()

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='Read-only pending migration report (default)')
    mode.add_argument('--apply', action='store_true', help='Back up first, then apply missing migrations')
    parser.add_argument('--backup-dir', help='Explicit private backup directory; required with --apply')
    args = parser.parse_args()
    try:
        asyncio.run(upgrade(apply=args.apply, backup_dir=args.backup_dir))
    except (RuntimeError, ValueError) as error:
        raise SystemExit(str(error)) from None
    except Exception:
        raise SystemExit('Upgrade could not complete. Credentials and database details are suppressed. Preserve the backup; inspect service permissions and restore into a NEW database if needed.') from None

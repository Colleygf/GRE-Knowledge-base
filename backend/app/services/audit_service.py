"""Only small metadata may enter the durable audit stream."""
from datetime import timedelta
from uuid import UUID
from app.core.time import utcnow
from app.models.management import AuditEvent

FORBIDDEN = {'password','password_hash','token','token_hash','api_key','secret','content','body','question','answer','reasoning','definition','explanation','text','note','source_ref','license_note'}

def _safe(value, depth=0):
    if depth > 4:
        raise ValueError('Audit metadata is too deeply nested')
    if isinstance(value, dict):
        if any(str(k).lower() in FORBIDDEN or len(str(k)) > 80 for k in value):
            raise ValueError('Private content is not permitted in audit metadata')
        return {str(k): _safe(v, depth+1) for k,v in value.items()}
    if isinstance(value, (list,tuple)):
        if len(value)>100: raise ValueError('Audit list too long')
        return [_safe(v,depth+1) for v in value]
    if isinstance(value, UUID): return str(value)
    if isinstance(value, str):
        if len(value)>160 or 'sk-' in value or 'Bearer ' in value: raise ValueError('Unsafe audit string')
        return value
    if value is None or type(value) in (bool,int,float): return value
    raise ValueError('Unsupported audit metadata')

def record_audit(db, actor_id, event_type, object_ref, summary, request_id, result='success'):
    if result not in ('success','failure'): raise ValueError('Invalid audit result')
    row=AuditEvent(actor_id=actor_id,event_type=event_type,object_ref=_safe(object_ref),
        before_after_summary=_safe(summary),request_id=str(request_id)[:100],result=result,
        retention_until=utcnow()+timedelta(days=90))
    db.add(row)
    return row

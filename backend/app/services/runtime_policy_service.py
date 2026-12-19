"""Versioned runtime policy and durable PostgreSQL model budget reservations."""
from datetime import datetime
from zoneinfo import ZoneInfo
from sqlalchemy import select,func,text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.errors import AppError
from app.models.management import RuntimePolicy, RuntimeQuotaReservation
from app.models.user import UserProfile
DEFAULTS={'review_intervals':[1,3,7,14,30],'ai_daily_limit':30,'qa_daily_limit':30,
          'ai_global_daily_limit':1000,'qa_global_daily_limit':1000,'ai_enabled':True,'qa_enabled':True,'deepseek_model':None,'deepseek_timeout_seconds':None,'deepseek_max_tokens':None}
async def management_lock(db):
    if db.bind.dialect.name=='postgresql':await db.execute(text('SELECT pg_advisory_xact_lock(741204)'))
class RuntimePolicyService:
    def __init__(self,db):self.db=db
    async def get(self,key):
        if key not in DEFAULTS:raise AppError('POLICY_UNKNOWN','未知配置项',422)
        row=await self.db.scalar(select(RuntimePolicy).where(RuntimePolicy.key==key).order_by(RuntimePolicy.version.desc()).limit(1))
        if row:return row.value
        if key.startswith('deepseek_'):
            from app.core.config import get_settings
            return getattr(get_settings(),key)
        return DEFAULTS[key]
    async def apply_provider(self,provider):
        client=getattr(provider,'client',provider)
        from app.ai.deepseek import DeepSeekProvider
        if isinstance(client,DeepSeekProvider):
            values={key:await self.get(key) for key in ('deepseek_model','deepseek_timeout_seconds','deepseek_max_tokens')}
            client.settings=client.settings.model_copy(update=values)
        return provider
    async def reserve(self,user_id,feature,request_key,call_metadata=None):
        if feature not in ('ai','qa') or not request_key or len(request_key)>100:raise AppError('INVALID_QUOTA_REQUEST','配额请求无效',422)
        # Dedicated PG transaction: even provider failures/outer rollback consume one
        # conservative paid attempt. Plain user reads never wait for caller's row lock.
        if self.db.bind.dialect.name=='postgresql':
            async with AsyncSession(self.db.bind,expire_on_commit=False) as ledger:
                row=await RuntimePolicyService(ledger)._reserve(user_id,feature,request_key,call_metadata)
                await ledger.commit()
                return row
        return await self._reserve(user_id,feature,request_key,call_metadata)
    async def _reserve(self,user_id,feature,request_key,call_metadata):
        if self.db.bind.dialect.name=='postgresql':await self.db.execute(text('SELECT pg_advisory_xact_lock(741205)'))
        user=await self.db.scalar(select(UserProfile).where(UserProfile.id==user_id))
        if not user or user.status!='active':raise AppError('FORBIDDEN','账户不可用',403)
        if not await self.get(feature+'_enabled'):raise AppError('MODEL_DISABLED','管理员已暂停该模型功能，请使用人工流程',503)
        prior=await self.db.scalar(select(RuntimeQuotaReservation).where(RuntimeQuotaReservation.user_id==user_id,RuntimeQuotaReservation.feature==feature,RuntimeQuotaReservation.request_key==request_key))
        if prior:return prior
        today=datetime.now(ZoneInfo('Asia/Shanghai')).date()
        day=select(func.count()).select_from(RuntimeQuotaReservation).where(RuntimeQuotaReservation.feature==feature,RuntimeQuotaReservation.usage_date==today)
        total=await self.db.scalar(day)
        if total>=await self.get(feature+'_global_daily_limit'):raise AppError('MODEL_GLOBAL_QUOTA_EXCEEDED','今日系统模型预算已用尽，请使用人工流程',429)
        count=await self.db.scalar(day.where(RuntimeQuotaReservation.user_id==user_id))
        if count>=await self.get(feature+'_daily_limit'):raise AppError('MODEL_QUOTA_EXCEEDED','今日模型调用额度已用尽，请使用人工流程或明日再试',429)
        row=RuntimeQuotaReservation(user_id=user_id,feature=feature,request_key=request_key,usage_date=today,
                                    call_metadata=call_metadata)
        self.db.add(row);await self.db.flush();return row


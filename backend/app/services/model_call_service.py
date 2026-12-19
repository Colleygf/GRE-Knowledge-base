from asyncio import CancelledError
from time import monotonic
from uuid import uuid4

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models.management import RuntimeQuotaReservation
from app.services.runtime_policy_service import RuntimePolicyService


class ModelCallService:
    def __init__(self, db, request_id, feature):
        self.db = db
        self.policy = RuntimePolicyService(db)
        self.request_id = request_id
        self.feature = feature

    async def reserve(self, user_id, stage, provider):
        client = getattr(provider, 'client', provider)
        settings = getattr(client, 'settings', None)
        return await self.policy.reserve(user_id, self.feature, str(uuid4()), {
            'request_id': self.request_id,
            'stage': stage,
            'requested_model': getattr(settings, 'deepseek_model', None),
            'status': 'started',
        })

    async def invoke(self, reservation, operation):
        started = monotonic()
        metadata = dict(reservation.call_metadata)
        try:
            reply = await operation()
        except AppError as error:
            status = 'skipped' if error.code == 'AI_NOT_CONFIGURED' else 'failed'
            metadata.update(status=status, error_code=error.code)
            raise
        except CancelledError:
            metadata.update(status='cancelled')
            raise
        except Exception:
            metadata.update(status='failed', error_code='MODEL_CALL_FAILED')
            raise
        else:
            metadata.update(status='succeeded', actual_model=reply.model, token_usage=reply.token_usage)
            return reply
        finally:
            metadata['latency_ms'] = int((monotonic() - started) * 1000)
            if self.db.bind.dialect.name == 'postgresql':
                # The business transaction can roll back after the provider has charged for the call.
                async with AsyncSession(self.db.bind) as ledger:
                    await ledger.execute(update(RuntimeQuotaReservation)
                        .where(RuntimeQuotaReservation.id == reservation.id).values(call_metadata=metadata))
                    await ledger.commit()
            else:
                reservation.call_metadata = metadata

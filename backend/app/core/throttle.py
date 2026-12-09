import threading
from collections import defaultdict, deque
from datetime import datetime, timedelta

from app.core.errors import AppError
from app.core.time import utcnow


class LoginThrottle:
    """进程内登录失败锁定。

    概要设计要求“连续 5 次失败锁 15 分钟”。现有 29 张表没有失败计数字段，
    P1 先用进程内计数；多实例部署时替换为 Redis 或新增审计表（需变更评审）。
    """

    def __init__(self, limit: int = 5, lock_minutes: int = 15) -> None:
        self.limit = limit
        self.lock_minutes = lock_minutes
        self._failures: dict[str, deque[datetime]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: datetime) -> deque[datetime]:
        window_start = now - timedelta(minutes=self.lock_minutes)
        events = self._failures[key]
        while events and events[0] < window_start:
            events.popleft()
        return events

    def ensure_allowed(self, username: str) -> None:
        key = username.strip().lower()
        now = utcnow()
        with self._lock:
            events = self._prune(key, now)
            if len(events) >= self.limit:
                raise AppError(
                    code="AUTH_LOCKED",
                    message=f"登录失败次数过多，请 {self.lock_minutes} 分钟后再试",
                    status_code=429,
                    details={"retry_after_seconds": self.lock_minutes * 60},
                )

    def record_failure(self, username: str) -> None:
        key = username.strip().lower()
        now = utcnow()
        with self._lock:
            events = self._prune(key, now)
            events.append(now)

    def clear(self, username: str) -> None:
        key = username.strip().lower()
        with self._lock:
            self._failures.pop(key, None)


_throttle: LoginThrottle | None = None


def get_login_throttle() -> LoginThrottle:
    global _throttle
    if _throttle is None:
        from app.core.config import get_settings

        settings = get_settings()
        _throttle = LoginThrottle(settings.login_fail_limit, settings.login_lock_minutes)
    return _throttle

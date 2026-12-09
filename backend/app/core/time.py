from datetime import UTC, datetime


def utcnow() -> datetime:
    """带时区的 UTC 当前时间；业务时间统一存 UTC，展示时再转 Asia/Shanghai。"""
    return datetime.now(UTC)


def ensure_aware(value: datetime) -> datetime:
    """SQLite 等驱动可能返回 naive datetime，统一补成 UTC。"""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value

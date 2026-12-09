import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Argon2id 加盐哈希；数据库只保存该值。"""
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def generate_session_token() -> str:
    """随机不透明令牌，只在登录响应中出现一次。"""
    return secrets.token_urlsafe(32)


def hash_token(raw_token: str) -> str:
    """服务端只保存令牌的 SHA-256，不保存原文。"""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

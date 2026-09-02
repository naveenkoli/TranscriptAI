"""JWT authentication utilities for TranscriptAI."""

from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from passlib.context import CryptContext

from config.settings import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
security = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def create_token(user_id: int, email: str, role: str, name: str) -> str:
    payload = {
        "sub":   str(user_id),
        "email": email,
        "role":  role,
        "name":  name,
        "exp":   datetime.utcnow() + timedelta(hours=settings.jwt_expire_hours),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> dict:
    if not credentials:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = decode_token(credentials.credentials)
        return {
            "id":    int(payload["sub"]),
            "email": payload["email"],
            "role":  payload["role"],
            "name":  payload["name"],
        }
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")


async def require_manager(user: dict = Depends(get_current_user)) -> dict:
    """Requires manager or admin role."""
    if user["role"] not in ("manager", "admin"):
        raise HTTPException(status_code=403, detail="Manager or admin access required")
    return user


async def require_admin(user: dict = Depends(get_current_user)) -> dict:
    """Requires admin role."""
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user

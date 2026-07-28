from datetime import datetime, timedelta, timezone
import hmac
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import get_settings
from app.database import get_db
from app.models import User
from app.schemas.domain import LoginRequest

router = APIRouter(prefix="/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)


@router.post("/login")
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not _verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Invalid credentials")
    settings = get_settings()
    token = jwt.encode(
        {"sub": user.email, "uid": user.id, "exp": datetime.now(timezone.utc) + timedelta(hours=8)},
        settings.secret_key,
        algorithm="HS256",
    )
    return {"access_token": token, "token_type": "bearer", "user": {"name": user.name, "email": user.email}}


def _verify_password(password: str, stored: str) -> bool:
    if stored.startswith(("$2a$", "$2b$", "$2y$")):
        from passlib.context import CryptContext
        return CryptContext(schemes=["bcrypt"], deprecated="auto").verify(password, stored)
    return hmac.compare_digest(password, stored)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    if not credentials:
        raise HTTPException(401, "Authentication required")
    try:
        payload = jwt.decode(credentials.credentials, get_settings().secret_key, algorithms=["HS256"])
        email = payload.get("sub")
    except JWTError as exc:
        raise HTTPException(401, "Invalid or expired token") from exc
    user = await db.scalar(select(User).where(User.email == email))
    if not user:
        raise HTTPException(401, "User no longer exists")
    return user

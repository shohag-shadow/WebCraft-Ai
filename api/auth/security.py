from datetime import datetime,timedelta,timezone
import jwt
from pwdlib import PasswordHash
from settings import DatabaseSettings, auth_settings

pwd_hash = PasswordHash.recommended()

def hash_password(plain:str)->str:
    return pwd_hash.hash(plain)

def verify_password(plain_password:str,hashed_password:str)->bool:
    return pwd_hash.verify(plain_password,hashed_password)

def create_access_token(subject: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=auth_settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload = {"sub": subject, "type": "access", "exp": expire}
    return jwt.encode(payload, auth_settings.SECRET_KEY, algorithm=auth_settings.ALGORITHM)


def create_refresh_token(subject: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        days=auth_settings.REFRESH_TOKEN_EXPIRE_DAYS
    )
    payload = {"sub": subject, "type": "refresh", "exp": expire}
    return jwt.encode(payload, auth_settings.SECRET_KEY, algorithm=auth_settings.ALGORITHM)
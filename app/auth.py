import hashlib
import secrets
import time
from typing import Literal

import bcrypt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import get_db
from .models import Token, User

router = APIRouter(prefix="/api")
bearer = HTTPBearer()
TOKEN_LIFETIME = 30 * 24 * 3600


class Profile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = []
    city: str
    address: str = ""
    budget: int = Field(gt=0)


class Signup(Profile):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)  # bcrypt's limit is 72 bytes


class Login(BaseModel):
    email: EmailStr
    password: str


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    # Only the hash is stored, so a leaked database does not leak usable tokens.
    db.add(Token(token_hash=_hash(token), user_id=user.id,
                 expires_at=int(time.time()) + TOKEN_LIFETIME))
    db.commit()
    return token


def user_from_token(db: Session, token: str) -> User | None:
    """Shared by the REST routes now and the MCP server later."""
    row = db.get(Token, _hash(token))
    if row is None or row.expires_at < time.time():
        return None
    return db.get(User, row.user_id)


def current_user(creds: HTTPAuthorizationCredentials = Depends(bearer),
                 db: Session = Depends(get_db)) -> User:
    user = user_from_token(db, creds.credentials)
    if user is None:
        raise HTTPException(401, "Invalid or expired token")
    return user


def _create_user(db: Session, profile: Profile, **extra) -> User:
    data = profile.model_dump(include=set(Profile.model_fields))
    data["allergens"] = [a.strip().lower() for a in data["allergens"]]
    user = User(**data, **extra)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Email already registered")
    return user


@router.post("/signup")
def signup(body: Signup, db: Session = Depends(get_db)):
    try:
        password_hash = bcrypt.hashpw(body.password.encode(), bcrypt.gensalt()).decode()
    except ValueError:
        raise HTTPException(422, "Password is too long")
    user = _create_user(db, body, email=body.email.lower(), password_hash=password_hash)
    return {"token": issue_token(db, user)}


@router.post("/login")
def login(body: Login, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    password = body.password.encode()
    if (user is None or len(password) > 72
            or not bcrypt.checkpw(password, user.password_hash.encode())):
        raise HTTPException(401, "Wrong email or password")
    return {"token": issue_token(db, user)}


@router.post("/eval/token")
def eval_token(profile: Profile, db: Session = Depends(get_db)):
    return {"token": issue_token(db, _create_user(db, profile))}


@router.get("/me", response_model=Profile)
def me(user: User = Depends(current_user)):
    return Profile.model_validate(user, from_attributes=True)

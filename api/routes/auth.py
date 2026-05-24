"""Authentication endpoints — register, login."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import authenticate_user, create_access_token, create_user
from api.schemas import LoginRequest, TokenResponse, RegisterRequest, RegisterResponse
from db.session import get_db

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
async def register(
    body: LoginRequest,
    db: AsyncSession = Depends(get_db),
) -> RegisterResponse:
    """Create a new user account."""
    try:
        user = await create_user(body.username, body.password, db=db)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return RegisterResponse(user_id=user["user_id"], username=user["username"])


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Authenticate and return a JWT access token."""
    user = await authenticate_user(body.username, body.password, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )
    token = create_access_token(
        {"sub": user["user_id"], "username": user["username"], "role": user["role"]}
    )
    return TokenResponse(access_token=token)

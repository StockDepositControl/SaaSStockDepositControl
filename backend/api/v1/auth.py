from backend.api.dependencies.services import get_auth_service
from backend.app.users.models import (
    AuthToken,
    LoginCredentials,
    RegisterResponse,
    UserRegisterRequest,
)
from backend.app.users.services import AuthService
from fastapi import APIRouter, Depends, status

router = APIRouter()


@router.post("/login", response_model=AuthToken)
async def login(
    credentials: LoginCredentials,
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthToken:
    """
    Login endpoint that verifies username + password credentials against db_users
    and returns a signed JWT token with user claims.
    """
    return await auth_service.authenticate(
        username=credentials.username, password=credentials.password
    )


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register New Auditor Account",
    description=(
        "Public self-registration with username and confirmed password. Creates an "
        "inactive auditor account awaiting branch assignment and activation by the "
        "System Administrator."
    ),
)
async def register(
    payload: UserRegisterRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> RegisterResponse:
    user = await auth_service.register(
        username=payload.username, password=payload.password
    )
    return RegisterResponse(
        user_id=user.user_id,
        username=user.username,
        roles=user.roles,
        is_active=user.is_active,
        branch_id=user.branch_id,
        message=(
            "Account created with role auditor in inactive state. "
            "Contact the System Administrator for branch assignment and activation."
        ),
    )

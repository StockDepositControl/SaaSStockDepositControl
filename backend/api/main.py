import logging
import os
import sys
from contextlib import asynccontextmanager
from typing import Optional

from dotenv import load_dotenv
from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Add the parent directory to the python path to resolve 'backend' imports correctly
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))


from backend.api.dependencies import get_connection_provider
from backend.api.exception_handlers import register_exception_handlers
from backend.api.middlewares.observability import (
    RequestObservabilityMiddleware,
    configure_access_logger,
)
from backend.api.middlewares.tenant_auth import TenantAuthMiddleware
from backend.api.v1.articles import router as articles_router
from backend.api.v1.auth import router as auth_router
from backend.api.v1.branches import router as branches_router
from backend.api.v1.enterprises import router as enterprises_router
from backend.api.v1.health import router as health_router
from backend.api.v1.profile import router as profile_router
from backend.api.v1.reports import router as reports_router
from backend.api.v1.stock import router as stock_router
from backend.api.v1.users import router as users_router

# Load environment configuration
load_dotenv()

logger = logging.getLogger(__name__)

INSECURE_SECRET_KEYS = {"", "changeme", "changeme_secret_key", "secret"}
MIN_SECRET_KEY_LENGTH = 32


def validate_production_secret_key() -> None:
    """Refuse to start in production with a trivial SECRET_KEY (sole authority for this
    check)."""
    if os.getenv("ENVIRONMENT", "development").strip().lower() != "production":
        return
    secret_key = os.getenv("SECRET_KEY", "")
    if secret_key in INSECURE_SECRET_KEYS or len(secret_key) < MIN_SECRET_KEY_LENGTH:
        logger.critical(
            "CRITICAL: Application refused to start in production with insecure "
            "SECRET_KEY"
        )
        raise RuntimeError("Insecure SECRET_KEY configured")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # App startup
    validate_production_secret_key()
    yield
    # App shutdown: dispose of active SQLAlchemy connection pools
    provider = get_connection_provider()
    if hasattr(provider, "dispose"):
        await provider.dispose()


# Regex to permit local development over private LANs (192.168.x.x, 10.x.x.x,
# 172.16-31.x.x, localhost)
LOCAL_NETWORK_ORIGIN_REGEX = r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)(:\d+)?$"


def _is_production(environment: str) -> bool:
    return environment.strip().lower() == "production"


def build_cors_config(environment: str, cors_origins: str) -> dict[str, object]:
    """
    Returns kwargs for CORSMiddleware:
    - In production: no private-LAN regex, and wildcard `*` entries are stripped
      from CORS_ORIGINS (incompatible with allow_credentials=True).
    - Otherwise (development/test): the private-LAN/localhost regex is enabled.
    """
    origins = [origin.strip() for origin in cors_origins.split(",") if origin.strip()]
    production = _is_production(environment)
    if production:
        origins = [origin for origin in origins if origin != "*"]
    return {
        "allow_origins": origins,
        "allow_origin_regex": None if production else LOCAL_NETWORK_ORIGIN_REGEX,
        "allow_credentials": True,
        "allow_methods": ["*"],
        "allow_headers": ["*"],
    }


def _build_v1_router() -> APIRouter:
    v1_router = APIRouter(prefix="/api/v1")
    v1_router.include_router(health_router, tags=["Health"])
    v1_router.include_router(auth_router, prefix="/auth", tags=["Auth"])
    v1_router.include_router(profile_router, prefix="/profile", tags=["Profile"])
    v1_router.include_router(articles_router, prefix="/articles", tags=["Articles"])
    v1_router.include_router(stock_router, prefix="/stock", tags=["Stock & Audit"])
    v1_router.include_router(
        enterprises_router, prefix="/enterprises", tags=["Enterprises"]
    )
    v1_router.include_router(branches_router, prefix="/branches", tags=["Branches"])
    v1_router.include_router(reports_router, prefix="/reports", tags=["Reports"])
    v1_router.include_router(users_router, prefix="/users", tags=["Users"])
    return v1_router


def create_app(
    *,
    environment: Optional[str] = None,
    cors_origins: Optional[str] = None,
) -> FastAPI:
    """Builds the API application; arguments default to ENVIRONMENT/CORS_ORIGINS."""
    if environment is None:
        environment = os.getenv("ENVIRONMENT", "development")
    if cors_origins is None:
        cors_origins = os.getenv("CORS_ORIGINS", "")

    application = FastAPI(
        title="SaaS Stock Deposit Control API",
        description="Backend API for the SaaS Stock Deposit Control system.",
        version="1.0.0",
        lifespan=lifespan,
    )

    configure_access_logger()

    # Middleware added last is outermost (locked order):
    # CORSMiddleware -> RequestObservabilityMiddleware -> TenantAuthMiddleware.
    application.add_middleware(TenantAuthMiddleware)
    application.add_middleware(RequestObservabilityMiddleware)
    application.add_middleware(
        CORSMiddleware, **build_cors_config(environment, cors_origins)
    )

    # Centralized exception handlers registration
    register_exception_handlers(application)

    # Base health route (for infrastructure probes)
    application.include_router(health_router, tags=["Health"])
    application.include_router(_build_v1_router())
    return application


app = create_app()

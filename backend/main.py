import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Set

import bcrypt
import jwt
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ai_analyzer import (
    MissingOpenAIKeyError,
    OpenAIRequestError,
    OpenAIResponseError,
    analyze_resources,
)
from azure_scanner import (
    AzureCliAuthError,
    AzureCliCommandError,
    AzureCliNotInstalledError,
    ResourceGroupNotFoundError,
    analyze_resource_group,
    list_resource_groups,
)
from db import (
    Database,
    DatabaseNotConfiguredError,
    DatabaseOperationError,
)


load_dotenv()

JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24
BACKEND_DIR = Path(__file__).resolve().parent
FRONTEND_DIST_DIR = BACKEND_DIR.parent / "frontend" / "dist"


def _get_cors_origins() -> list[str]:
    configured_origins = os.getenv("CORS_ORIGINS", "").strip()
    if configured_origins:
        return [origin.strip() for origin in configured_origins.split(",") if origin.strip()]
    return ["http://localhost:5173"]


def _frontend_dist_available() -> bool:
    return FRONTEND_DIST_DIR.is_dir() and (FRONTEND_DIST_DIR / "index.html").is_file()

app = FastAPI(title="AI Cloud Cost Detective Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalyzeRequest(BaseModel):
    resource_group: str
    analysis_id: Optional[str] = None


class AuthRequest(BaseModel):
    email: str
    password: str


class ProgressManager:
    def __init__(self) -> None:
        self.active_connections: Dict[str, Set[WebSocket]] = {}
        self.message_history: Dict[str, list[Dict[str, Any]]] = {}

    async def connect(self, analysis_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.setdefault(analysis_id, set()).add(websocket)

        for event in self.message_history.get(analysis_id, []):
            await websocket.send_json(event)

    def disconnect(self, analysis_id: str, websocket: WebSocket) -> None:
        connections = self.active_connections.get(analysis_id)
        if not connections:
            return

        connections.discard(websocket)
        if not connections:
            self.active_connections.pop(analysis_id, None)

    async def publish(self, analysis_id: str, message: str, *, status: str = "running") -> None:
        event = {
            "analysis_id": analysis_id,
            "message": message,
            "status": status,
        }
        self.message_history.setdefault(analysis_id, []).append(event)

        stale_connections = []
        for websocket in self.active_connections.get(analysis_id, set()):
            try:
                await websocket.send_json(event)
            except Exception:
                stale_connections.append(websocket)

        for websocket in stale_connections:
            self.disconnect(analysis_id, websocket)


def _raise_http_error(exc: Exception) -> None:
    if isinstance(exc, HTTPException):
        raise exc

    if isinstance(exc, AzureCliNotInstalledError):
        raise HTTPException(
            status_code=500,
            detail={
                "error": "azure_cli_not_installed",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, AzureCliAuthError):
        raise HTTPException(
            status_code=401,
            detail={
                "error": "azure_cli_not_logged_in",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, ResourceGroupNotFoundError):
        raise HTTPException(
            status_code=404,
            detail={
                "error": "resource_group_not_found",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, AzureCliCommandError):
        raise HTTPException(
            status_code=500,
            detail={
                "error": "azure_cli_command_failed",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, MissingOpenAIKeyError):
        raise HTTPException(
            status_code=500,
            detail={
                "error": "openai_api_key_missing",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, OpenAIRequestError):
        raise HTTPException(
            status_code=502,
            detail={
                "error": "openai_request_failed",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, OpenAIResponseError):
        raise HTTPException(
            status_code=502,
            detail={
                "error": "openai_invalid_response",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, DatabaseNotConfiguredError):
        raise HTTPException(
            status_code=500,
            detail={
                "error": "database_not_configured",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, DatabaseOperationError):
        raise HTTPException(
            status_code=500,
            detail={
                "error": "database_operation_failed",
                "message": str(exc),
            },
        ) from exc

    raise HTTPException(
        status_code=500,
        detail={
            "error": "internal_server_error",
            "message": "An unexpected error occurred.",
        },
    ) from exc


def _get_database(request: Request) -> Database:
    database = getattr(request.app.state, "db", None)
    if database is None:
        raise DatabaseOperationError("Database is not initialized.")
    return database


def _normalize_email(email: str) -> str:
    normalized_email = email.strip().lower()
    if "@" not in normalized_email or "." not in normalized_email.split("@")[-1]:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_email",
                "message": "Provide a valid email address.",
            },
        )
    return normalized_email


def _validate_password(password: str) -> None:
    if len(password) < 8:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_password",
                "message": "Password must be at least 8 characters long.",
            },
        )


def _get_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET", "").strip()
    if not secret:
        raise HTTPException(
            status_code=500,
            detail={
                "error": "jwt_secret_missing",
                "message": "JWT_SECRET is not set. Add it to the backend environment.",
            },
        )
    return secret


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def _create_access_token(user: Dict[str, Any]) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user["id"],
        "email": user["email"],
        "iat": now,
        "exp": now + timedelta(hours=JWT_EXPIRATION_HOURS),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)


async def _get_user_from_token(token: str, database: Database) -> Dict[str, Any]:
    try:
        payload = jwt.decode(token, _get_jwt_secret(), algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=401,
            detail={
                "error": "token_expired",
                "message": "Your session has expired. Please log in again.",
            },
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail={
                "error": "invalid_token",
                "message": "The provided authentication token is invalid.",
            },
        ) from exc

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=401,
            detail={
                "error": "invalid_token",
                "message": "The authentication token is missing its subject.",
            },
        )

    user = await database.get_user_by_id(user_id)
    if user is None:
        raise HTTPException(
            status_code=401,
            detail={
                "error": "user_not_found",
                "message": "The authenticated user no longer exists.",
            },
        )

    return user


def _extract_bearer_token(request: Request) -> str:
    authorization = request.headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=401,
            detail={
                "error": "authentication_required",
                "message": "Provide an Authorization header with a Bearer token.",
            },
        )
    return token.strip()


async def get_current_user(request: Request) -> Dict[str, Any]:
    database = _get_database(request)
    token = _extract_bearer_token(request)

    try:
        return await _get_user_from_token(token, database)
    except Exception as exc:
        _raise_http_error(exc)


def _build_auth_response(user: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "token": _create_access_token(user),
        "user": {
            "id": user["id"],
            "email": user["email"],
            "created_at": user["created_at"],
        },
    }


@app.on_event("startup")
async def on_startup() -> None:
    app.state.db = Database()
    await app.state.db.connect()
    await app.state.db.init_schema()
    app.state.progress_manager = ProgressManager()


@app.on_event("shutdown")
async def on_shutdown() -> None:
    database = getattr(app.state, "db", None)
    if database is not None:
        await database.disconnect()


@app.post("/api/auth/signup")
async def signup(payload: AuthRequest, request: Request) -> Dict[str, Any]:
    database = _get_database(request)
    email = _normalize_email(payload.email)
    _validate_password(payload.password)

    try:
        existing_user = await database.get_user_by_email(email)
        password_hash = await run_in_threadpool(_hash_password, payload.password)

        if existing_user and existing_user.get("password_hash"):
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "user_already_exists",
                    "message": "An account already exists for that email address.",
                },
            )

        if existing_user:
            user = await database.set_user_password(existing_user["id"], password_hash)
        else:
            user = await database.create_user(email, password_hash)

        return _build_auth_response(user)
    except Exception as exc:
        _raise_http_error(exc)


@app.post("/api/auth/login")
async def login(payload: AuthRequest, request: Request) -> Dict[str, Any]:
    database = _get_database(request)
    email = _normalize_email(payload.email)
    _validate_password(payload.password)

    try:
        user = await database.get_user_by_email(email)
        if user is None or not user.get("password_hash"):
            raise HTTPException(
                status_code=401,
                detail={
                    "error": "invalid_credentials",
                    "message": "Email or password is incorrect.",
                },
            )

        password_valid = await run_in_threadpool(
            _verify_password,
            payload.password,
            user["password_hash"],
        )
        if not password_valid:
            raise HTTPException(
                status_code=401,
                detail={
                    "error": "invalid_credentials",
                    "message": "Email or password is incorrect.",
                },
            )

        return _build_auth_response(user)
    except Exception as exc:
        _raise_http_error(exc)


@app.get("/api/resource-groups")
async def get_resource_groups(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    del current_user

    try:
        resource_groups = await run_in_threadpool(list_resource_groups)
        return {"resource_groups": resource_groups}
    except Exception as exc:
        _raise_http_error(exc)


@app.post("/api/analyze")
async def analyze(
    payload: AnalyzeRequest,
    request: Request,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    resource_group = payload.resource_group.strip()
    if not resource_group:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_request",
                "message": "The 'resource_group' field is required.",
            },
        )

    analysis_id = (payload.analysis_id or "").strip() or str(uuid.uuid4())
    database = _get_database(request)
    progress_manager: ProgressManager = request.app.state.progress_manager

    try:
        await database.create_analysis(
            analysis_id=analysis_id,
            user_id=current_user["id"],
            resource_group=resource_group,
            status="running",
        )

        await progress_manager.publish(analysis_id, "Fetching resource groups...")
        known_groups = await run_in_threadpool(list_resource_groups)
        if not any(group.get("name", "").lower() == resource_group.lower() for group in known_groups):
            raise ResourceGroupNotFoundError(
                f"Resource group '{resource_group}' does not exist or is not accessible."
            )

        await progress_manager.publish(analysis_id, f"Scanning resources in {resource_group}...")
        scan_result = await run_in_threadpool(analyze_resource_group, resource_group)

        await progress_manager.publish(analysis_id, "Analyzing costs with AI...")
        analysis = await run_in_threadpool(
            analyze_resources,
            scan_result["resources"],
            resource_group=scan_result["resource_group"],
        )

        final_result = {
            "analysis_id": analysis_id,
            **scan_result,
            "analysis": analysis,
        }

        await progress_manager.publish(analysis_id, "Storing results...")
        await database.complete_analysis(
            analysis_id=analysis_id,
            resources_scanned=scan_result["resource_count"],
            issues_found=len(analysis.get("issues", [])),
            estimated_savings=analysis.get("estimated_savings", {}).get(
                "estimated_monthly_savings_range_usd"
            ),
            analysis_result=final_result,
            status="complete",
        )

        await progress_manager.publish(analysis_id, "Analysis complete", status="complete")
        return final_result
    except Exception as exc:
        try:
            await database.fail_analysis(analysis_id=analysis_id, error_message=str(exc))
        except Exception:
            pass
        await progress_manager.publish(
            analysis_id,
            f"Analysis failed: {str(exc)}",
            status="failed",
        )
        _raise_http_error(exc)


@app.get("/api/history")
async def get_history(
    request: Request,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    database = _get_database(request)

    try:
        history = await database.get_user_history(current_user["id"])
        return {"history": history}
    except Exception as exc:
        _raise_http_error(exc)


@app.websocket("/ws/progress/{analysis_id}")
async def websocket_progress(websocket: WebSocket, analysis_id: str) -> None:
    database = getattr(websocket.app.state, "db", None)
    progress_manager: ProgressManager = websocket.app.state.progress_manager

    if database is None:
        await websocket.close(code=1011, reason="Database unavailable")
        return

    token = (websocket.query_params.get("token") or "").strip()
    if not token:
        await websocket.close(code=4401, reason="Authentication required")
        return

    try:
        await _get_user_from_token(token, database)
    except HTTPException:
        await websocket.close(code=4401, reason="Invalid token")
        return

    await progress_manager.connect(analysis_id, websocket)

    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        progress_manager.disconnect(analysis_id, websocket)


@app.get("/", include_in_schema=False)
async def serve_frontend_root() -> FileResponse:
    if not _frontend_dist_available():
        raise HTTPException(
            status_code=404,
            detail={
                "error": "frontend_not_built",
                "message": "Frontend build output was not found. Run the frontend build before serving the app.",
            },
        )

    return FileResponse(FRONTEND_DIST_DIR / "index.html")


@app.get("/{full_path:path}", include_in_schema=False)
async def serve_frontend(full_path: str) -> FileResponse:
    if full_path.startswith("api") or full_path.startswith("ws"):
        raise HTTPException(
            status_code=404,
            detail={
                "error": "not_found",
                "message": "The requested API route does not exist.",
            },
        )

    if not _frontend_dist_available():
        raise HTTPException(
            status_code=404,
            detail={
                "error": "frontend_not_built",
                "message": "Frontend build output was not found. Run the frontend build before serving the app.",
            },
        )

    asset_path = (FRONTEND_DIST_DIR / full_path).resolve()
    try:
        asset_path.relative_to(FRONTEND_DIST_DIR.resolve())
    except ValueError as exc:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "not_found",
                "message": "The requested file could not be resolved.",
            },
        ) from exc

    if asset_path.is_file():
        return FileResponse(asset_path)

    if "." in Path(full_path).name:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "asset_not_found",
                "message": f"Static asset '{full_path}' was not found.",
            },
        )

    return FileResponse(FRONTEND_DIST_DIR / "index.html")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)

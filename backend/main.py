import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Set

import bcrypt
import jwt
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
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
from aws_scanner import (
    AwsCliAuthError,
    AwsCliCommandError,
    AwsCliNotInstalledError,
    AwsCliPermissionError,
    AwsRegionNotEnabledError,
    AwsRoleAssumptionError,
    assume_role,
    get_active_services,
    get_caller_account_id,
    list_enabled_regions,
    scan_resources_for_services,
)
from db import (
    Database,
    DatabaseNotConfiguredError,
    DatabaseOperationError,
)


load_dotenv()

JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24
AWS_ACCOUNT_ID_PATTERN = re.compile(r"^\d{12}$")
ROLE_ARN_PATTERN = re.compile(r"^arn:aws[a-zA-Z-]*:iam::\d{12}:role/.+$")
BACKEND_DIR = Path(__file__).resolve().parent
FRONTEND_DIST_DIR = BACKEND_DIR.parent / "frontend" / "dist"


def _get_cors_origins() -> list[str]:
    configured_origins = os.getenv("CORS_ORIGINS", "").strip()
    if configured_origins:
        return [origin.strip() for origin in configured_origins.split(",") if origin.strip()]
    return ["http://localhost:5173"]


def _frontend_dist_available() -> bool:
    return FRONTEND_DIST_DIR.is_dir() and (FRONTEND_DIST_DIR / "index.html").is_file()


def _assume_role_for_account(account: Dict[str, Any]) -> Dict[str, str]:
    return assume_role(
        account["role_arn"],
        external_id=account.get("external_id"),
    )


app = FastAPI(title="AI Cloud Cost Detective Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalyzeRequest(BaseModel):
    account_id: str
    region: str
    analysis_id: Optional[str] = None


class AuthRequest(BaseModel):
    email: str
    password: str


class AwsAccountRequest(BaseModel):
    account_id: str
    account_name: str
    role_arn: str
    external_id: Optional[str] = None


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

    if isinstance(exc, AwsCliNotInstalledError):
        raise HTTPException(
            status_code=500,
            detail={
                "error": "aws_cli_not_installed",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, AwsCliAuthError):
        raise HTTPException(
            status_code=500,
            detail={
                "error": "aws_credentials_unavailable",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, AwsCliPermissionError):
        raise HTTPException(
            status_code=403,
            detail={
                "error": "aws_permissions_error",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, AwsRoleAssumptionError):
        raise HTTPException(
            status_code=403,
            detail={
                "error": "aws_assume_role_failed",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, AwsRegionNotEnabledError):
        raise HTTPException(
            status_code=422,
            detail={
                "error": "aws_region_not_enabled",
                "message": str(exc),
            },
        ) from exc

    if isinstance(exc, AwsCliCommandError):
        raise HTTPException(
            status_code=500,
            detail={
                "error": "aws_cli_command_failed",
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


def _normalize_account_id(account_id: str) -> str:
    normalized_account_id = account_id.strip()
    if not AWS_ACCOUNT_ID_PATTERN.fullmatch(normalized_account_id):
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_account_id",
                "message": "AWS account id must be a 12-digit number.",
            },
        )
    return normalized_account_id


def _normalize_account_name(account_name: str) -> str:
    normalized_name = account_name.strip()
    if not normalized_name:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_account_name",
                "message": "Account name is required.",
            },
        )
    return normalized_name


def _normalize_role_arn(role_arn: str) -> str:
    normalized_role_arn = role_arn.strip()
    if not ROLE_ARN_PATTERN.fullmatch(normalized_role_arn):
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_role_arn",
                "message": "Provide a valid AWS IAM role ARN for cross-account access.",
            },
        )
    return normalized_role_arn


def _normalize_optional_external_id(external_id: Optional[str]) -> Optional[str]:
    if external_id is None:
        return None
    normalized_external_id = external_id.strip()
    return normalized_external_id or None


def _normalize_region(region: str) -> str:
    normalized_region = region.strip()
    if not normalized_region:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_region",
                "message": "AWS region is required.",
            },
        )
    return normalized_region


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


async def _get_user_aws_account(
    database: Database,
    *,
    user_id: str,
    account_id: str,
) -> Dict[str, Any]:
    account = await database.get_aws_account_for_user(user_id, account_id)
    if account is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "aws_account_not_found",
                "message": f"No connected AWS account was found for account id '{account_id}'.",
            },
        )
    return account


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


@app.get("/api/accounts")
async def get_accounts(
    request: Request,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    database = _get_database(request)

    try:
        accounts = await database.list_aws_accounts_for_user(current_user["id"])
        return {"accounts": accounts}
    except Exception as exc:
        _raise_http_error(exc)


@app.post("/api/accounts/connect")
async def connect_account(
    payload: AwsAccountRequest,
    request: Request,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    database = _get_database(request)

    account_id = _normalize_account_id(payload.account_id)
    account_name = _normalize_account_name(payload.account_name)
    role_arn = _normalize_role_arn(payload.role_arn)
    external_id = _normalize_optional_external_id(payload.external_id)

    try:
        account = await database.upsert_aws_account(
            user_id=current_user["id"],
            account_id=account_id,
            account_name=account_name,
            role_arn=role_arn,
            external_id=external_id,
        )
        return {"account": account}
    except Exception as exc:
        _raise_http_error(exc)


@app.get("/api/regions")
async def get_regions(
    request: Request,
    account_id: str = Query(...),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    database = _get_database(request)
    normalized_account_id = _normalize_account_id(account_id)

    try:
        account = await _get_user_aws_account(
            database,
            user_id=current_user["id"],
            account_id=normalized_account_id,
        )
        auth_env = await run_in_threadpool(_assume_role_for_account, account)
        regions = await run_in_threadpool(list_enabled_regions, auth_env)
        return {"regions": regions}
    except Exception as exc:
        _raise_http_error(exc)


@app.post("/api/analyze")
async def analyze(
    payload: AnalyzeRequest,
    request: Request,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    account_id = _normalize_account_id(payload.account_id)
    region = _normalize_region(payload.region)
    analysis_id = (payload.analysis_id or "").strip() or str(uuid.uuid4())

    database = _get_database(request)
    progress_manager: ProgressManager = request.app.state.progress_manager

    try:
        account = await _get_user_aws_account(
            database,
            user_id=current_user["id"],
            account_id=account_id,
        )

        await database.create_analysis(
            analysis_id=analysis_id,
            user_id=current_user["id"],
            aws_account_id=account["account_id"],
            region=region,
            status="running",
        )

        await progress_manager.publish(
            analysis_id,
            f"Assuming role into {account['account_id']}...",
        )
        auth_env = await run_in_threadpool(_assume_role_for_account, account)
        caller_account_id = await run_in_threadpool(get_caller_account_id, auth_env)
        enabled_regions = await run_in_threadpool(list_enabled_regions, auth_env)
        enabled_region_names = {item["name"] for item in enabled_regions}
        if region not in enabled_region_names:
            raise AwsRegionNotEnabledError(
                f"Region '{region}' is not enabled or accessible for AWS account '{account['account_id']}'."
            )

        await progress_manager.publish(analysis_id, "Fetching active billed services...")
        active_services = await run_in_threadpool(
            get_active_services,
            auth_env,
            target_account_id=account["account_id"],
            caller_account_id=caller_account_id,
        )

        await progress_manager.publish(
            analysis_id,
            f"Scanning active resources in {region}...",
        )
        scan_result = await run_in_threadpool(
            scan_resources_for_services,
            auth_env,
            account_id=account["account_id"],
            account_name=account["account_name"],
            region=region,
            active_services=active_services,
        )

        await progress_manager.publish(analysis_id, "Analyzing costs with AI...")
        analysis = await run_in_threadpool(
            analyze_resources,
            scan_result["resources"],
            account_id=scan_result["account_id"],
            account_name=scan_result["account_name"],
            region=scan_result["region"],
            active_services=scan_result["active_services"],
            warnings=scan_result["warnings"],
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

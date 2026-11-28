import json
import logging
import os
import re
import sqlite3
import uuid
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any, AsyncGenerator

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from project.celery_app import celery_app
from project.database import connection, initialize_database
from project.security import (
    ACCESS_TOKEN_SECONDS,
    REFRESH_TOKEN_SECONDS,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[2] / "my_yolov8_model.pt"
STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_UPLOAD_DIR = Path(__file__).resolve().parents[2] / "uploads"
ACCESS_COOKIE = "panelcheck_access"
REFRESH_COOKIE = "panelcheck_refresh"
logger = logging.getLogger(__name__)


class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class HealthResponse(BaseModel):
    status: str
    model: str
    classes: list[str]
    redis: str
    worker: str


def _cookie_secure() -> bool:
    return os.environ.get("COOKIE_SECURE", "false").strip().lower() in {"1", "true", "yes"}


def _normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    return normalized


def _user_payload(user: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": user["id"],
        "name": user["name"],
        "email": user["email"],
        "created_at": user["created_at"],
    }


def _issue_cookies(response: Response, user: sqlite3.Row) -> None:
    user_id = int(user["id"])
    token_version = int(user["token_version"])
    secure = _cookie_secure()
    response.set_cookie(
        ACCESS_COOKIE,
        create_token(user_id, token_version, "access", ACCESS_TOKEN_SECONDS),
        max_age=ACCESS_TOKEN_SECONDS,
        httponly=True,
        secure=secure,
        samesite="strict",
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        create_token(user_id, token_version, "refresh", REFRESH_TOKEN_SECONDS),
        max_age=REFRESH_TOKEN_SECONDS,
        httponly=True,
        secure=secure,
        samesite="strict",
        path="/",
    )


def get_current_user(request: Request) -> dict[str, Any]:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    try:
        claims = decode_token(token, "access")
    except ValueError as error:
        raise HTTPException(status_code=401, detail="Your session has expired. Sign in again.") from error
    with connection() as database:
        user = database.execute(
            "SELECT id, name, email, token_version, created_at FROM users WHERE id = ?",
            (int(claims["sub"]),),
        ).fetchone()
    if user is None or user["token_version"] != claims["ver"]:
        raise HTTPException(status_code=401, detail="Your session has expired. Sign in again.")
    return _user_payload(user)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncGenerator[None, None]:
    if len(os.environ.get("JWT_SECRET", "").encode("utf-8")) < 32:
        raise RuntimeError("Set JWT_SECRET to a random secret of at least 32 characters.")
    model_path = Path(os.environ.get("YOLO_MODEL_PATH", str(DEFAULT_MODEL_PATH))).expanduser()
    if not model_path.is_file():
        raise FileNotFoundError(
            f"YOLO model not found at {model_path}. Place my_yolov8_model.pt "
            "in the project root or set YOLO_MODEL_PATH."
        )
    initialize_database()
    Path(os.environ.get("UPLOAD_DIR", str(DEFAULT_UPLOAD_DIR))).expanduser().mkdir(
        parents=True, exist_ok=True
    )
    application.state.model_path = model_path.resolve()
    yield


app = FastAPI(
    title="PanelCheck — AI Car Damage Detector",
    description="User accounts and asynchronous YOLO image inspection.",
    version="2.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
async def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/auth/signup", status_code=201)
def signup(
    payload: SignupRequest, response: Response
) -> dict[str, Any]:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Name cannot be blank.")
    email = _normalize_email(payload.email)
    password_hash = hash_password(payload.password)
    try:
        with connection() as database:
            database.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (name, email, password_hash),
            )
            user = database.execute(
                "SELECT id, name, email, token_version, created_at FROM users WHERE email = ?",
                (email,),
            ).fetchone()
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="An account with that email already exists.") from error
    _issue_cookies(response, user)
    return {"user": _user_payload(user)}


@app.post("/api/auth/login")
def login(payload: LoginRequest, response: Response) -> dict[str, Any]:
    email = _normalize_email(payload.email)
    with connection() as database:
        user = database.execute(
            """
            SELECT id, name, email, password_hash, token_version, created_at
            FROM users WHERE email = ?
            """,
            (email,),
        ).fetchone()
    if user is None or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    _issue_cookies(response, user)
    return {"user": _user_payload(user)}


@app.post("/api/auth/refresh")
def refresh(request: Request, response: Response) -> dict[str, Any]:
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="Sign in again to continue.")
    try:
        claims = decode_token(token, "refresh")
    except ValueError as error:
        raise HTTPException(status_code=401, detail="Your session has expired. Sign in again.") from error
    with connection() as database:
        user = database.execute(
            "SELECT id, name, email, token_version, created_at FROM users WHERE id = ?",
            (int(claims["sub"]),),
        ).fetchone()
    if user is None or user["token_version"] != claims["ver"]:
        raise HTTPException(status_code=401, detail="Your session has expired. Sign in again.")
    _issue_cookies(response, user)
    return {"user": _user_payload(user)}


@app.post("/api/auth/logout", status_code=204)
def logout(request: Request, response: Response) -> Response:
    token = request.cookies.get(REFRESH_COOKIE) or request.cookies.get(ACCESS_COOKIE)
    if token:
        try:
            claims = decode_token(token, "refresh")
        except ValueError:
            try:
                claims = decode_token(token, "access")
            except ValueError:
                claims = None
        if claims is not None:
            with connection() as database:
                database.execute(
                    "UPDATE users SET token_version = token_version + 1 WHERE id = ?",
                    (int(claims["sub"]),),
                )
    response.delete_cookie(ACCESS_COOKIE, path="/", httponly=True, secure=_cookie_secure(), samesite="strict")
    response.delete_cookie(REFRESH_COOKIE, path="/", httponly=True, secure=_cookie_secure(), samesite="strict")
    response.status_code = 204
    return response


@app.get("/api/auth/me")
def me(current_user: Annotated[dict[str, Any], Depends(get_current_user)]) -> dict[str, Any]:
    return {"user": current_user}


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    try:
        with celery_app.connection_for_read() as broker:
            broker.ensure_connection(max_retries=0)
    except Exception as error:
        raise HTTPException(status_code=503, detail="Redis is unavailable.") from error
    try:
        workers = celery_app.control.inspect(timeout=1).ping()
    except Exception as error:
        raise HTTPException(status_code=503, detail="No Celery worker is responding.") from error
    if not workers:
        raise HTTPException(status_code=503, detail="No Celery worker is responding.")
    model_path = app.state.model_path
    return HealthResponse(
        status="ready" if model_path.is_file() else "unavailable",
        model=model_path.name,
        classes=[],
        redis="ready",
        worker="ready",
    )


@app.post("/api/predict", status_code=202)
async def predict(
    file: Annotated[UploadFile, File(description="Image to inspect")],
    current_user: Annotated[dict[str, Any], Depends(get_current_user)],
    confidence: Annotated[float, Query(ge=0, le=1)] = 0.0,
) -> dict[str, str]:
    content = await file.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        await file.close()
        raise HTTPException(status_code=413, detail="Image must be 10 MB or smaller.")
    try:
        with Image.open(BytesIO(content)) as uploaded_image:
            if uploaded_image.width * uploaded_image.height > MAX_IMAGE_PIXELS:
                raise HTTPException(
                    status_code=413,
                    detail="Image dimensions must not exceed 25 megapixels.",
                )
            uploaded_image.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise HTTPException(status_code=400, detail="Upload a valid image file.") from error
    finally:
        await file.close()

    upload_dir = Path(os.environ.get("UPLOAD_DIR", str(DEFAULT_UPLOAD_DIR))).expanduser()
    upload_dir.mkdir(parents=True, exist_ok=True)
    analysis_id = str(uuid.uuid4())
    upload_path = upload_dir / f"{analysis_id}.upload"
    original_name = Path((file.filename or "image").replace("\\", "/")).name[:255] or "image"
    upload_path.write_bytes(content)
    try:
        with connection() as database:
            database.execute(
                "INSERT INTO analyses (id, user_id, status, filename) VALUES (?, ?, 'queued', ?)",
                (analysis_id, int(current_user["id"]), original_name),
            )
        from project.worker import process_prediction

        await run_in_threadpool(process_prediction.delay, analysis_id, str(upload_path), confidence)
    except Exception as error:
        upload_path.unlink(missing_ok=True)
        with connection() as database:
            database.execute(
                """
                UPDATE analyses SET status = 'failed',
                    error_message = 'Unable to queue image analysis.',
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (analysis_id,),
            )
        logger.exception("Could not queue image analysis %s", analysis_id)
        raise HTTPException(status_code=503, detail="The analysis worker is unavailable.") from error
    return {"job_id": analysis_id, "status": "queued"}


@app.get("/api/jobs/{job_id}")
def get_job(
    job_id: str,
    current_user: Annotated[dict[str, Any], Depends(get_current_user)],
) -> dict[str, Any]:
    with connection() as database:
        job = database.execute(
            """
            SELECT id, status, filename, result_json, error_message, created_at, updated_at
            FROM analyses WHERE id = ? AND user_id = ?
            """,
            (job_id, int(current_user["id"])),
        ).fetchone()
    if job is None:
        raise HTTPException(status_code=404, detail="Analysis job not found.")
    result: dict[str, Any] = {
        "job_id": job["id"],
        "status": job["status"],
        "filename": job["filename"],
        "created_at": job["created_at"],
        "updated_at": job["updated_at"],
    }
    if job["result_json"]:
        result["result"] = json.loads(job["result_json"])
    if job["error_message"]:
        result["error"] = job["error_message"]
    return result


@app.get("/api/history")
def history(
    current_user: Annotated[dict[str, Any], Depends(get_current_user)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict[str, list[dict[str, Any]]]:
    with connection() as database:
        rows = database.execute(
            """
            SELECT id, status, filename, created_at, updated_at
            FROM analyses WHERE user_id = ?
            ORDER BY created_at DESC LIMIT ?
            """,
            (int(current_user["id"]), limit),
        ).fetchall()
    return {
        "items": [
            {
                "job_id": row["id"],
                "status": row["status"],
                "filename": row["filename"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]
    }

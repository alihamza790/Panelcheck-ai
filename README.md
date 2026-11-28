# PanelCheck AI

**Self-hosted vehicle damage inspection powered by computer vision.**

PanelCheck lets users submit vehicle photos, run asynchronous YOLOv8 segmentation, and review annotated results. The application includes account authentication, a FastAPI service, SQLite persistence, and Redis-backed Celery workers.

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Celery](https://img.shields.io/badge/Jobs-Celery-37814A?logo=celery&logoColor=white)](https://docs.celeryq.dev/)
[![Redis](https://img.shields.io/badge/Queue-Redis-DC382D?logo=redis&logoColor=white)](https://redis.io/)
[![SQLite](https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![YOLOv8](https://img.shields.io/badge/Vision-YOLOv8-111F68)](https://www.ultralytics.com/)

> **Model:** The default checkpoint is `my_yolov8_model.pt`. Detection labels and quality depend on the checkpoint and its training data. Model predictions are an inspection aid, not a substitute for professional vehicle assessment.

## Contents

- [Product overview](#product-overview)
- [Architecture](#architecture)
- [Technology](#technology)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [API reference](#api-reference)
- [Security and data handling](#security-and-data-handling)
- [Testing](#testing)
- [Model training](#model-training)
- [Project structure](#project-structure)
- [Deployment considerations](#deployment-considerations)

## Product overview

PanelCheck provides:

- Account signup, login, refresh, and logout.
- Short-lived JWT access tokens and refresh tokens in `HttpOnly` cookies.
- Per-account analysis records and history.
- Image upload validation (10 MB and 25 megapixel limits).
- Asynchronous YOLO image analysis through Celery and Redis.
- Detection labels, confidence scores, bounding boxes, and an annotated image.
- OpenAPI documentation at `/docs` and `/redoc`.

## Architecture

```mermaid
flowchart LR
    subgraph Browser["Client"]
        User["User"]
        UI["PanelCheck web UI<br/>HTML · CSS · JavaScript"]
        User --> UI
    end

    subgraph Service["Application services"]
        API["FastAPI<br/>Auth · Uploads · Job API"]
        Auth["JWT cookies<br/>PBKDF2 password hashes"]
        Worker["Celery worker<br/>YOLO inference"]
        Model["YOLOv8 checkpoint"]
        API --- Auth
        Worker --> Model
    end

    subgraph Storage["Data and messaging"]
        DB[("SQLite<br/>Users · Analyses · Results")]
        Redis[("Redis<br/>Celery broker")]
        Uploads[("Temporary upload directory<br/>Shared by API and worker")]
    end

    UI -->|"Sign in · Sign up · API requests"| API
    API -->|"Read/write account and job data"| DB
    API -->|"Stage validated image"| Uploads
    API -->|"Enqueue job reference"| Redis
    Redis -->|"Deliver task"| Worker
    Worker -->|"Read and remove upload"| Uploads
    Worker -->|"Persist result and status"| DB
    UI -->|"Poll job status"| API
    API -->|"Job state and detections"| UI
```

### Analysis lifecycle

1. A user signs in; the API issues access and refresh cookies.
2. The browser uploads an image to the authenticated prediction endpoint.
3. The API validates the image, stores a temporary upload, records the job in SQLite, and queues its identifier through Redis.
4. A Celery worker loads the model, runs inference, writes the result and final status to SQLite, then removes the temporary upload.
5. The browser polls the job endpoint and renders the detections when the job completes.

The API and worker must use the same database and upload paths. Redis carries task messages; image bytes and prediction results are stored outside the queue.

## Technology

| Layer | Components |
| --- | --- |
| Web client | HTML, CSS, JavaScript |
| API | Python 3.10+, FastAPI, Uvicorn |
| Authentication | HS256 JWTs, `HttpOnly` cookies, PBKDF2 password hashing |
| Database | SQLite |
| Background processing | Celery, Redis |
| Computer vision | Ultralytics YOLOv8, Pillow |

## Getting started

### Prerequisites

- Python 3.10 or newer.
- Redis running locally or at a reachable URL.
- The model checkpoint `my_yolov8_model.pt`, or a compatible checkpoint configured with `YOLO_MODEL_PATH`.

### Install Python dependencies

From the repository root:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
```

### Start Redis

For a local Docker-based Redis instance:

```powershell
docker run --name panelcheck-redis -p 6379:6379 -d redis:7-alpine
```

If Redis is already installed, start it using the method appropriate for your system.

### Start the API

In the first terminal, from the repository root:

```powershell
$env:JWT_SECRET = (python -c "import secrets; print(secrets.token_urlsafe(48))")
$env:REDIS_URL = "redis://localhost:6379/0"
$env:COOKIE_SECURE = "false"
python -m uvicorn project.main:app --reload
```

Keep the generated `JWT_SECRET` private and stable. The API requires a secret of at least 32 characters.

### Start the Celery worker

In a second terminal, activate the same virtual environment and use the same Redis, database, upload, and model configuration as the API:

```powershell
.\.venv\Scripts\Activate.ps1
$env:REDIS_URL = "redis://localhost:6379/0"
celery -A project.celery_app:celery_app worker --loglevel=INFO --pool=solo
```

`--pool=solo` is suitable for local development on Windows. The worker does not need `JWT_SECRET`.

Open [http://127.0.0.1:8000](http://127.0.0.1:8000), create an account, and submit an image. The API health endpoint reports whether Redis and a Celery worker respond:

- [OpenAPI / Swagger UI](http://127.0.0.1:8000/docs)
- [Alternative API documentation](http://127.0.0.1:8000/redoc)
- [Service health](http://127.0.0.1:8000/api/health)

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `JWT_SECRET` | Required by API | Secret used to sign access and refresh JWTs; minimum 32 characters. Generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis Celery broker and result-backend URL. |
| `DATABASE_PATH` | `<repository>/panelcheck.sqlite3` | SQLite database location. |
| `UPLOAD_DIR` | `<repository>/uploads` | Temporary image directory shared by the API and worker. |
| `YOLO_MODEL_PATH` | `<repository>/my_yolov8_model.pt` | Model checkpoint used by the worker. |
| `COOKIE_SECURE` | `false` | Set to `true` when the application is served over HTTPS. |
| `HOST` | `127.0.0.1` | Bind address when starting with the `project` command. |
| `PORT` | `8000` | Bind port when starting with the `project` command. |

Set environment variables in the API and worker terminals as appropriate. `REDIS_URL`, `DATABASE_PATH`, `UPLOAD_DIR`, and `YOLO_MODEL_PATH` must agree between both processes. Only the API needs `JWT_SECRET` and `COOKIE_SECURE`.

## API reference

All authenticated endpoints use the cookies set by signup or login.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `POST` | `/api/auth/signup` | Create an account and sign in. |
| `POST` | `/api/auth/login` | Sign in with email and password. |
| `POST` | `/api/auth/refresh` | Renew access and refresh cookies. |
| `POST` | `/api/auth/logout` | Invalidate the account's tokens and clear cookies. |
| `GET` | `/api/auth/me` | Return the current account. |
| `GET` | `/api/health` | Check Redis, Celery worker, and model configuration. |
| `POST` | `/api/predict` | Validate and enqueue an image analysis. |
| `GET` | `/api/jobs/{job_id}` | Get an owned job's status and, when complete, its result. |
| `GET` | `/api/history` | List the current account's recent analyses. |

### Create an account and submit an image

The following PowerShell example uses a cookie jar to retain the session:

```powershell
curl.exe -c cookies.txt -H "Content-Type: application/json" `
  -d '{"name":"Test User","email":"test@example.com","password":"correct horse battery"}' `
  http://127.0.0.1:8000/api/auth/signup

curl.exe -b cookies.txt -X POST `
  "http://127.0.0.1:8000/api/predict?confidence=0.25" `
  -F "file=@C:\images\vehicle.jpg"
```

The prediction endpoint returns `202 Accepted`:

```json
{
  "job_id": "f5bb7ae0-06cd-4500-8c03-1d3c5230af2f",
  "status": "queued"
}
```

Poll `GET /api/jobs/{job_id}` using the same cookie jar. A completed job includes:

| Field | Description |
| --- | --- |
| `image_width`, `image_height` | Processed image dimensions in pixels. |
| `detection_count` | Number of detected objects. |
| `detections` | Class ID, class name, confidence, and `[x1, y1, x2, y2]` bounding box for each detection. |
| `annotated_image` | JPEG data URL containing the annotated image. |

`GET /api/history?limit=25` returns the signed-in user's recent analyses. The limit must be between 1 and 100. A user cannot read another user's jobs or history.

## Security and data handling

- Passwords are stored as salted PBKDF2 hashes; plaintext passwords are not stored.
- Access and refresh JWTs are signed with HS256 and delivered in `HttpOnly`, `SameSite=Strict` cookies. Access tokens expire after 15 minutes; refresh tokens expire after 7 days.
- Set `COOKIE_SECURE=true` in HTTPS deployments. Never commit or log `JWT_SECRET`.
- Logout increments the account token version, invalidating that account's existing tokens.
- Prediction and history endpoints require authentication and scope records to the current account.
- Uploaded images are size- and dimension-checked. Temporary files are removed by the worker after processing; analysis metadata and result JSON remain in SQLite.

## Testing

The standard-library tests cover password hashing, JWT verification, and SQLite initialization:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

## Model training

[`Model.ipynb`](Model.ipynb) contains the separate Google Colab-oriented training workflow. It prepares a YOLO-format dataset, trains a YOLOv8 segmentation model, evaluates it, and can export a checkpoint. Place the resulting model in the repository root or set `YOLO_MODEL_PATH`.

The notebook expects a compatible dataset; training data and results are not bundled or guaranteed. Detection quality depends on the checkpoint, dataset, and confidence threshold.

## Project structure

```text
.
├── Model.ipynb
├── my_yolov8_model.pt
├── pyproject.toml
├── README.md
├── tests/
│   ├── test_database.py
│   └── test_security.py
└── src/project/
    ├── __init__.py
    ├── main.py
    ├── database.py
    ├── security.py
    ├── celery_app.py
    ├── worker.py
    └── static/
        ├── app.js
        ├── index.html
        └── styles.css
```

## Deployment considerations

The default SQLite database and upload directory are intended for a single-host deployment. Run the API and worker with access to the same database file and upload directory; do not place a SQLite database on an unsupported network filesystem. For multi-host or higher-throughput deployments, plan a migration to a server database and shared object storage, then configure durable backups, Redis authentication/TLS, HTTPS, and managed secrets.

Check the model and dataset licenses and validate detection quality for your intended use before deployment.

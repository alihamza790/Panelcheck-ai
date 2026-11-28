import os

from celery import Celery

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery(
    "panelcheck",
    broker=REDIS_URL,
    backend=REDIS_URL,
    include=["project.worker"],
)
celery_app.conf.update(
    accept_content=["json"],
    task_serializer="json",
    result_serializer="json",
    task_track_started=True,
    task_ignore_result=True,
    result_expires=3600,
    enable_utc=True,
    broker_connection_retry_on_startup=True,
)

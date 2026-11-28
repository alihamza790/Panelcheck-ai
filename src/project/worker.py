import base64
import json
import os
import threading
from io import BytesIO
from pathlib import Path
from typing import Any

from celery.utils.log import get_task_logger
from PIL import Image, UnidentifiedImageError

from project.celery_app import celery_app
from project.database import connection

MAX_IMAGE_PIXELS = 25_000_000
DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[2] / "my_yolov8_model.pt"
logger = get_task_logger(__name__)
_model: Any = None
_model_lock = threading.Lock()


def _get_model() -> Any:
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                model_path = Path(
                    os.environ.get("YOLO_MODEL_PATH", str(DEFAULT_MODEL_PATH))
                ).expanduser()
                if not model_path.is_file():
                    raise FileNotFoundError(f"YOLO model not found at {model_path}.")
                from ultralytics import YOLO

                _model = YOLO(str(model_path))
    return _model


def _analyze(upload_path: str, confidence: float) -> dict[str, Any]:
    try:
        with Image.open(upload_path) as uploaded_image:
            if uploaded_image.width * uploaded_image.height > MAX_IMAGE_PIXELS:
                raise ValueError("Image dimensions must not exceed 25 megapixels.")
            uploaded_image.load()
            image = uploaded_image.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("Upload a valid image file.") from error

    model = _get_model()
    with _model_lock:
        result = model.predict(source=image, conf=confidence, verbose=False)[0]
        annotated = result.plot()
    detections = []
    boxes = result.boxes
    if boxes is not None:
        names = model.names
        for class_id, score, coordinates in zip(
            boxes.cls.tolist(),
            boxes.conf.tolist(),
            boxes.xyxy.tolist(),
        ):
            class_index = int(class_id)
            class_name = names[class_index]
            detections.append(
                {
                    "class_id": class_index,
                    "class_name": str(class_name),
                    "confidence": float(score),
                    "bounding_box": [float(value) for value in coordinates],
                }
            )

    output = Image.fromarray(annotated[..., ::-1])
    output_buffer = BytesIO()
    output.save(output_buffer, format="JPEG", quality=90)
    encoded_image = base64.b64encode(output_buffer.getvalue()).decode("ascii")
    return {
        "image_width": image.width,
        "image_height": image.height,
        "detection_count": len(detections),
        "detections": detections,
        "annotated_image": f"data:image/jpeg;base64,{encoded_image}",
    }


@celery_app.task(name="project.process_prediction")
def process_prediction(analysis_id: str, upload_path: str, confidence: float) -> dict[str, Any]:
    try:
        with connection() as database:
            database.execute(
                "UPDATE analyses SET status = 'processing', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (analysis_id,),
            )
        result = _analyze(upload_path, confidence)
        with connection() as database:
            database.execute(
                """
                UPDATE analyses
                SET status = 'completed', result_json = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (json.dumps(result), analysis_id),
            )
        return result
    except Exception:
        with connection() as database:
            database.execute(
                """
                UPDATE analyses
                SET status = 'failed', error_message = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                ("Image analysis failed. Check that the worker and model are available.", analysis_id),
            )
        logger.exception("Image analysis failed for job %s", analysis_id)
        raise
    finally:
        Path(upload_path).unlink(missing_ok=True)

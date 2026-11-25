import base64
import os
import threading
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any, AsyncIterator

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[2] / "my_yolov8_model.pt"
STATIC_DIR = Path(__file__).resolve().parent / "static"


class Detection(BaseModel):
    class_id: int
    class_name: str
    confidence: float
    bounding_box: list[float]


class PredictionResponse(BaseModel):
    image_width: int
    image_height: int
    detection_count: int
    detections: list[Detection]
    annotated_image: str


class HealthResponse(BaseModel):
    status: str
    model: str
    classes: list[str]


def _class_names(names: Any) -> list[str]:
    if isinstance(names, dict):
        return [str(name) for _, name in sorted(names.items())]
    return [str(name) for name in names]


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    model_path = Path(os.environ.get("YOLO_MODEL_PATH", str(DEFAULT_MODEL_PATH))).expanduser()
    if not model_path.is_file():
        raise FileNotFoundError(
            f"YOLO model not found at {model_path}. Place my_yolov8_model.pt "
            "in the project root or set YOLO_MODEL_PATH."
        )

    from ultralytics import YOLO

    application.state.model = YOLO(str(model_path))
    application.state.model_path = model_path.resolve()
    application.state.inference_lock = threading.Lock()
    yield


app = FastAPI(
    title="YOLO Car Damage Detector",
    description="Detect and segment car damage in uploaded images.",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
async def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    model = app.state.model
    return HealthResponse(
        status="ready",
        model=app.state.model_path.name,
        classes=_class_names(model.names),
    )


def _run_prediction(model: Any, image: Image.Image, confidence: float) -> tuple[Any, Any]:
    with app.state.inference_lock:
        result = model.predict(source=image, conf=confidence, verbose=False)[0]
        annotated = result.plot()
    return result, annotated


@app.post("/api/predict", response_model=PredictionResponse)
async def predict(
    file: Annotated[UploadFile, File(description="Image to inspect")],
    confidence: Annotated[float, Query(ge=0, le=1)] = 0.0,
) -> PredictionResponse:
    content = await file.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image must be 10 MB or smaller.")

    try:
        with Image.open(BytesIO(content)) as uploaded_image:
            if uploaded_image.width * uploaded_image.height > MAX_IMAGE_PIXELS:
                raise HTTPException(
                    status_code=413,
                    detail="Image dimensions must not exceed 25 megapixels.",
                )
            uploaded_image.load()
            image = uploaded_image.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise HTTPException(status_code=400, detail="Upload a valid image file.") from error
    finally:
        await file.close()

    model = app.state.model
    result, annotated = await run_in_threadpool(_run_prediction, model, image, confidence)

    detections: list[Detection] = []
    boxes = result.boxes
    if boxes is not None:
        names = model.names
        for class_id, score, coordinates in zip(
            boxes.cls.tolist(),
            boxes.conf.tolist(),
            boxes.xyxy.tolist(),
        ):
            class_index = int(class_id)
            class_name = names[class_index] if not isinstance(names, dict) else names[class_index]
            detections.append(
                Detection(
                    class_id=class_index,
                    class_name=str(class_name),
                    confidence=float(score),
                    bounding_box=[float(value) for value in coordinates],
                )
            )

    output = Image.fromarray(annotated[..., ::-1])
    output_buffer = BytesIO()
    output.save(output_buffer, format="JPEG", quality=90)
    encoded_image = base64.b64encode(output_buffer.getvalue()).decode("ascii")

    return PredictionResponse(
        image_width=image.width,
        image_height=image.height,
        detection_count=len(detections),
        detections=detections,
        annotated_image=f"data:image/jpeg;base64,{encoded_image}",
    )

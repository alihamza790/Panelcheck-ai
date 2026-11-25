# PanelCheck — AI Car Damage Detector

PanelCheck is a self-hosted web application for inspecting vehicle photos with a trained YOLOv8 instance-segmentation model. Select or drop an image into the browser UI, submit it to the FastAPI service, and review the model's detections, confidence scores, and annotated image.

> **Model note:** The included checkpoint is `my_yolov8_model.pt`. The training notebook describes a YOLOv8 small segmentation model (`yolov8s-seg.pt`) fine-tuned for 50 epochs at 640 px. Actual class names and detection quality depend on the dataset used to produce the checkpoint.

## Technology

<p>
  <a href="https://www.python.org/"><img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white"></a>
  <a href="https://fastapi.tiangolo.com/"><img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white"></a>
  <a href="https://www.ultralytics.com/"><img alt="Ultralytics YOLO" src="https://img.shields.io/badge/Ultralytics-YOLOv8-111F68?logo=ultralytics&logoColor=white"></a>
  <a href="https://pillow.readthedocs.io/"><img alt="Pillow" src="https://img.shields.io/badge/Pillow-Image%20processing-4B6C4B"></a>
  <a href="https://developer.mozilla.org/en-US/docs/Web/JavaScript"><img alt="JavaScript" src="https://img.shields.io/badge/JavaScript-Frontend-F7DF1E?logo=javascript&logoColor=111"></a>
  <a href="https://developer.mozilla.org/en-US/docs/Web/HTML"><img alt="HTML5" src="https://img.shields.io/badge/HTML5-UI-E34F26?logo=html5&logoColor=white"></a>
  <a href="https://developer.mozilla.org/en-US/docs/Web/CSS"><img alt="CSS3" src="https://img.shields.io/badge/CSS3-Styles-1572B6?logo=css3&logoColor=white"></a>
</p>

## Contents

- [How it works](#how-it-works)
- [Architecture](#architecture)
- [Features](#features)
- [Requirements](#requirements)
- [Run locally](#run-locally)
- [Configuration](#configuration)
- [HTTP API](#http-api)
- [Train or replace the model](#train-or-replace-the-model)
- [Project structure](#project-structure)
- [Limits and troubleshooting](#limits-and-troubleshooting)

## How it works

1. On startup, the FastAPI application resolves the model checkpoint path and loads the YOLO model once. The service fails to start if the checkpoint is missing.
2. The browser checks `GET /api/health` and displays whether the model is ready.
3. A user selects or drops an image. The browser previews it locally, then sends it as multipart form data to `POST /api/predict`.
4. The API validates the upload, converts it to RGB, and runs inference in a worker thread. A lock serializes access to the shared model instance.
5. The response includes image dimensions, per-detection class and confidence, bounding-box coordinates, and a JPEG preview with the model's annotations encoded as a data URL.

The app does not include user accounts, a database, or an image archive. Uploaded images are sent to the server running this application for inference; deploy it only where you are comfortable processing those images.

## Architecture

```mermaid
flowchart LR
    U[User] -->|Choose or drop image| B[Browser UI<br/>HTML · CSS · JavaScript]
    B -->|GET /api/health| A[FastAPI application]
    B -->|POST /api/predict<br/>multipart image| A
    A --> V[Validate size, dimensions,<br/>and image format]
    V -->|RGB image| I[YOLOv8 segmentation model<br/>my_yolov8_model.pt]
    I -->|Boxes, classes, masks| P[Build detections<br/>and annotated JPEG]
    P -->|JSON + base64 data URL| B
    B --> R[Inspection results<br/>image, classes, confidence]
    N[Model.ipynb<br/>dataset prep and training] -. produces checkpoint .-> I
```

### Main components

| Component | Responsibility |
| --- | --- |
| `src/project/main.py` | Loads the checkpoint at application startup, serves the UI, validates images, runs inference, and defines the health and prediction APIs. |
| `src/project/static/` | Static browser interface for image selection, preview, API requests, status, and results. |
| `my_yolov8_model.pt` | Trained model checkpoint loaded by the service by default. |
| `Model.ipynb` | Google Colab-oriented notebook for dataset preparation, YOLO training, evaluation, prediction examples, and checkpoint export. |

## Features

- Drag-and-drop or file-picker image input with a client-side preview.
- Model readiness indicator and human-readable API errors.
- Detection count, class names, confidence percentages, and annotated image output.
- JSON API with an interactive OpenAPI page.
- Server-side upload limits: 10 MB per image and 25 megapixels.
- Configurable model checkpoint path.

## Requirements

- Python 3.10 or newer.
- The model checkpoint `my_yolov8_model.pt`, or a compatible checkpoint supplied using `YOLO_MODEL_PATH`.
- Dependencies declared in [`pyproject.toml`](pyproject.toml): FastAPI, Pillow, `python-multipart`, Ultralytics, and Uvicorn.

## Run locally

From the repository root, create and activate a virtual environment if you do not already have one, then install the project:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
```

Start the development server:

```powershell
python -m uvicorn project.main:app --reload
```

Open the application at [http://127.0.0.1:8000](http://127.0.0.1:8000).

Useful endpoints:

- Interactive API documentation: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- Alternative API documentation: [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)
- Model health: [http://127.0.0.1:8000/api/health](http://127.0.0.1:8000/api/health)

The application loads the checkpoint at startup. Keep the server process running while using the browser UI.

## Configuration

| Setting | Default | Description |
| --- | --- | --- |
| `YOLO_MODEL_PATH` | `<project-root>/my_yolov8_model.pt` | Path to the model checkpoint. The value can be an absolute path or a path relative to the process working directory. |

PowerShell example:

```powershell
$env:YOLO_MODEL_PATH = "C:\models\car-damage.pt"
python -m uvicorn project.main:app --reload
```

## HTTP API

### `GET /api/health`

Returns model readiness, the loaded checkpoint filename, and the model's class labels.

Example:

```json
{
  "status": "ready",
  "model": "my_yolov8_model.pt",
  "classes": ["example-class"]
}
```

The class list is read from the checkpoint; the example label above is illustrative.

### `POST /api/predict`

Submit an image using `multipart/form-data` with a required `file` field. An optional `confidence` query parameter sets the minimum detection confidence, from `0` to `1`; it defaults to `0.0`.

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/predict?confidence=0.25" `
  -F "file=@C:\images\vehicle.jpg"
```

Successful responses contain:

| Field | Type | Description |
| --- | --- | --- |
| `image_width`, `image_height` | integer | Dimensions of the processed image, in pixels. |
| `detection_count` | integer | Number of returned detections. |
| `detections` | array | Each item includes `class_id`, `class_name`, `confidence`, and `bounding_box`. |
| `annotated_image` | string | Base64-encoded JPEG data URL with model annotations. |

Each `bounding_box` is `[x1, y1, x2, y2]` in pixel coordinates. The annotated image is encoded as `data:image/jpeg;base64,...`.

Typical errors include `400` for invalid image data, `413` when the file exceeds 10 MB or the image exceeds 25 megapixels, and `422` for invalid request parameters.

## Train or replace the model

[`Model.ipynb`](Model.ipynb) is a separate, Google Colab-oriented workflow. The notebook:

1. Installs Ultralytics and `gdown`, and reports whether a CUDA GPU is available.
2. Downloads a dataset archive from Google Drive and extracts it.
3. Locates a YOLO `data.yaml` configuration and repairs dataset paths.
4. Fine-tunes `yolov8s-seg.pt` for 50 epochs using 640-pixel images and batch size 16.
5. Displays training outputs, evaluates box and mask mAP, and runs sample predictions.
6. Copies the resulting `best.pt` to `my_yolov8_model.pt` and optionally exports ONNX or copies the checkpoint to Google Drive.

The notebook expects a compatible YOLO-format segmentation dataset. Dataset availability, labels, and training results are not bundled or guaranteed by the inference app. Once a compatible checkpoint is available, place it in the project root or point `YOLO_MODEL_PATH` to it.

## Project structure

```text
.
├── Model.ipynb                  # Colab training and evaluation workflow
├── my_yolov8_model.pt            # Default trained model checkpoint
├── pyproject.toml                # Package metadata and Python dependencies
├── README.md
└── src/
    └── project/
        ├── __init__.py
        ├── main.py               # FastAPI app and inference endpoints
        └── static/
            ├── app.js            # Browser behavior and API integration
            ├── index.html        # Upload and results interface
            └── styles.css        # Responsive visual styling
```

## Limits and troubleshooting

- **Model not found at startup:** Ensure the checkpoint exists at the project root, or set `YOLO_MODEL_PATH` to the correct file before starting Uvicorn.
- **Model unavailable in the UI:** Check that the server started successfully and that `/api/health` responds. The model must load before the application can serve requests.
- **Upload rejected:** The API accepts image files up to 10 MB and 25 megapixels. The browser also checks the 10 MB limit before submission.
- **No detections:** A valid image can return an empty `detections` array. Results depend on the checkpoint, its training data, and the selected confidence threshold.
- **Slow first run:** Model initialization and the first prediction can take time, particularly when weights need to be loaded into memory.
- **GPU use:** Ultralytics selects an available execution device according to its runtime environment. The notebook reports CUDA availability for training; GPU availability is not required by the API interface.

This project is intended as an image-inspection aid. Model predictions are not a substitute for a professional vehicle inspection or repair assessment.

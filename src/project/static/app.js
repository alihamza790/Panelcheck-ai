const fileInput = document.querySelector("#image-file");
const dropzone = document.querySelector("#dropzone");
const previewWrap = document.querySelector("#preview-wrap");
const sourcePreview = document.querySelector("#source-preview");
const fileName = document.querySelector("#file-name");
const removeButton = document.querySelector("#remove-image");
const analyzeButton = document.querySelector("#analyze-button");
const errorMessage = document.querySelector("#error-message");
const resultEmpty = document.querySelector("#result-empty");
const resultContent = document.querySelector("#result-content");
const resultImage = document.querySelector("#result-image");
const resultCount = document.querySelector("#result-count");
const modelStatus = document.querySelector("#model-status");
const statusLabel = document.querySelector("#status-label");
let selectedFile = null;
let previewUrl = null;

function showError(message) {
  errorMessage.textContent = message;
  errorMessage.hidden = !message;
}

function setFile(file) {
  if (!file) return;
  if (!file.type.startsWith("image/")) {
    showError("Choose a supported image file.");
    return;
  }
  if (file.size > 10 * 1024 * 1024) {
    showError("This image is larger than 10 MB.");
    return;
  }

  if (previewUrl) URL.revokeObjectURL(previewUrl);
  selectedFile = file;
  previewUrl = URL.createObjectURL(file);
  sourcePreview.src = previewUrl;
  fileName.textContent = file.name;
  previewWrap.hidden = false;
  dropzone.hidden = true;
  analyzeButton.disabled = false;
  resultContent.hidden = true;
  resultEmpty.hidden = false;
  resultCount.textContent = "WAITING";
  resultCount.classList.remove("has-results");
  showError("");
}

fileInput.addEventListener("change", () => setFile(fileInput.files[0]));
removeButton.addEventListener("click", () => {
  selectedFile = null;
  fileInput.value = "";
  sourcePreview.removeAttribute("src");
  previewWrap.hidden = true;
  dropzone.hidden = false;
  analyzeButton.disabled = true;
  resultContent.hidden = true;
  resultEmpty.hidden = false;
  resultCount.textContent = "WAITING";
  resultCount.classList.remove("has-results");
  showError("");
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
});

for (const eventName of ["dragenter", "dragover"]) {
  dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropzone.classList.add("drag-over");
  });
}
for (const eventName of ["dragleave", "drop"]) {
  dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropzone.classList.remove("drag-over");
  });
}
dropzone.addEventListener("drop", (event) => setFile(event.dataTransfer.files[0]));

analyzeButton.addEventListener("click", async () => {
  if (!selectedFile) return;
  const formData = new FormData();
  formData.append("file", selectedFile);
  analyzeButton.disabled = true;
  analyzeButton.classList.add("loading");
  analyzeButton.querySelector("span:first-child").textContent = "Analyzing";
  showError("");

  try {
    const response = await fetch("/api/predict", {
      method: "POST",
      body: formData,
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "The image could not be analyzed.");

    resultImage.src = data.annotated_image;
    document.querySelector("#detection-total").textContent = data.detection_count;
    document.querySelector("#image-size").textContent = `${data.image_width} × ${data.image_height}`;
    resultCount.textContent = `${data.detection_count} FOUND`;
    resultCount.classList.add("has-results");
    renderDetections(data.detections);
    resultEmpty.hidden = true;
    resultContent.hidden = false;
  } catch (error) {
    showError(error.message || "Unable to connect to the prediction service.");
  } finally {
    analyzeButton.disabled = !selectedFile;
    analyzeButton.classList.remove("loading");
    analyzeButton.querySelector("span:first-child").textContent = "Analyze image";
  }
});

function renderDetections(detections) {
  const list = document.querySelector("#detection-list");
  list.replaceChildren();
  if (detections.length === 0) {
    const empty = document.createElement("p");
    empty.className = "result-empty-note";
    empty.textContent = "No damage was detected in this image.";
    empty.style.cssText = "color:var(--muted);font-size:11px;margin:2px 0";
    list.append(empty);
    return;
  }

  for (const detection of detections) {
    const row = document.createElement("div");
    row.className = "detection-row";
    const name = document.createElement("span");
    name.className = "detection-name";
    const swatch = document.createElement("span");
    swatch.className = "detection-swatch";
    const label = document.createElement("span");
    label.textContent = detection.class_name;
    name.append(swatch, label);
    const score = document.createElement("span");
    score.className = "detection-score";
    score.textContent = `${Math.round(detection.confidence * 100)}%`;
    row.append(name, score);
    list.append(row);
  }
}

async function checkModel() {
  try {
    const response = await fetch("/api/health");
    if (!response.ok) throw new Error("Model unavailable");
    await response.json();
    modelStatus.classList.add("ready");
    statusLabel.textContent = "Model ready";
  } catch {
    modelStatus.classList.add("error");
    statusLabel.textContent = "Model unavailable";
  }
}

checkModel();

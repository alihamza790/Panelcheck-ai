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
const authPanel = document.querySelector("#auth-panel");
const authForm = document.querySelector("#auth-form");
const authName = document.querySelector("#auth-name");
const nameField = document.querySelector("#name-field");
const authError = document.querySelector("#auth-error");
const authSubmit = document.querySelector("#auth-submit");
const workspace = document.querySelector("#workspace");
const logoutButton = document.querySelector("#logout-button");
let selectedFile = null;
let previewUrl = null;
let authMode = "login";

function showError(message) {
  errorMessage.textContent = message;
  errorMessage.hidden = !message;
}

function showAuthError(message) {
  authError.textContent = message;
  authError.hidden = !message;
}

function setLoggedIn() {
  authPanel.hidden = true;
  workspace.hidden = false;
  logoutButton.hidden = false;
  showAuthError("");
  checkModel();
}

function setLoggedOut() {
  authPanel.hidden = false;
  workspace.hidden = true;
  logoutButton.hidden = true;
}

function setAuthMode(mode) {
  authMode = mode;
  const isSignup = mode === "signup";
  nameField.hidden = !isSignup;
  authName.required = isSignup;
  authName.autocomplete = isSignup ? "name" : "off";
  authForm.elements.password.autocomplete = isSignup ? "new-password" : "current-password";
  authSubmit.textContent = isSignup ? "Create account" : "Sign in";
  document.querySelector("#auth-title").textContent = isSignup
    ? "Create your account"
    : "Sign in to inspect a vehicle";
  document.querySelectorAll("[data-auth-mode]").forEach((button) => {
    button.classList.toggle("active", button.dataset.authMode === mode);
  });
  showAuthError("");
}

async function fetchWithSession(url, options = {}) {
  const requestOptions = { credentials: "same-origin", ...options };
  let response = await fetch(url, requestOptions);
  if (response.status === 401 && !url.startsWith("/api/auth/")) {
    const refresh = await fetch("/api/auth/refresh", {
      method: "POST",
      credentials: "same-origin",
    });
    if (refresh.ok) response = await fetch(url, requestOptions);
  }
  return response;
}

async function checkSession() {
  try {
    let response = await fetch("/api/auth/me", { credentials: "same-origin" });
    if (response.status === 401) {
      const refresh = await fetch("/api/auth/refresh", {
        method: "POST",
        credentials: "same-origin",
      });
      if (refresh.ok) {
        response = await fetch("/api/auth/me", { credentials: "same-origin" });
      }
    }
    if (!response.ok) {
      setLoggedOut();
      return;
    }
    setLoggedIn();
  } catch {
    setLoggedOut();
    showAuthError("Unable to connect to the PanelCheck server.");
  }
}

document.querySelectorAll("[data-auth-mode]").forEach((button) => {
  button.addEventListener("click", () => setAuthMode(button.dataset.authMode));
});

authForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  showAuthError("");
  authSubmit.disabled = true;
  const payload = Object.fromEntries(new FormData(authForm));
  try {
    const response = await fetch(`/api/auth/${authMode}`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Unable to sign in.");
    setLoggedIn();
    authForm.reset();
    setAuthMode("login");
  } catch (error) {
    showAuthError(error.message || "Unable to connect to the PanelCheck server.");
  } finally {
    authSubmit.disabled = false;
  }
});

logoutButton.addEventListener("click", async () => {
  try {
    const response = await fetch("/api/auth/logout", {
      method: "POST",
      credentials: "same-origin",
    });
    if (!response.ok) throw new Error("Could not sign out. Please try again.");
    selectedFile = null;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
    fileInput.value = "";
    setLoggedOut();
  } catch (error) {
    showError(error.message || "Could not sign out. Please try again.");
  }
});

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

async function readJson(response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "The image could not be analyzed.");
  return data;
}

async function waitForJob(jobId) {
  for (let attempt = 0; attempt < 180; attempt += 1) {
    const response = await fetchWithSession(`/api/jobs/${encodeURIComponent(jobId)}`);
    const job = await readJson(response);
    if (job.status === "completed") return job.result;
    if (job.status === "failed") throw new Error(job.error || "Image analysis failed.");
    resultCount.textContent = job.status === "processing" ? "PROCESSING" : "QUEUED";
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  throw new Error("Analysis is taking longer than expected. Check your analysis history.");
}

analyzeButton.addEventListener("click", async () => {
  if (!selectedFile) return;
  const formData = new FormData();
  formData.append("file", selectedFile);
  analyzeButton.disabled = true;
  analyzeButton.classList.add("loading");
  analyzeButton.querySelector("span:first-child").textContent = "Analyzing";
  resultCount.textContent = "QUEUED";
  showError("");

  try {
    const response = await fetchWithSession("/api/predict", {
      method: "POST",
      body: formData,
    });
    const job = await readJson(response);
    const data = await waitForJob(job.job_id);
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
    resultCount.textContent = "FAILED";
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
    modelStatus.classList.remove("error");
    statusLabel.textContent = "Model and worker ready";
  } catch {
    modelStatus.classList.add("error");
    modelStatus.classList.remove("ready");
    statusLabel.textContent = "Model or worker unavailable";
  }
}

checkSession();

const form = document.getElementById("form");
const urlInput = document.getElementById("url");
const quality = document.getElementById("quality");
const audioWrap = document.getElementById("audioWrap");
const audioFormat = document.getElementById("audioFormat");
const subsWrap = document.getElementById("subsWrap");
const subtitles = document.getElementById("subtitles");
const submit = document.getElementById("submit");
const statusEl = document.getElementById("status");
const statusMsg = document.getElementById("statusMsg");
const statusPct = document.getElementById("statusPct");
const statusDetail = document.getElementById("statusDetail");
const barFill = document.getElementById("barFill");
const fileLink = document.getElementById("fileLink");

function syncQualityUI() {
  const audioOnly = quality.value === "audio";
  audioWrap.hidden = !audioOnly;
  subsWrap.hidden = audioOnly;
  if (audioOnly) subtitles.checked = false;
}

quality.addEventListener("change", syncQualityUI);
syncQualityUI();

function setBusy(busy) {
  submit.disabled = busy;
  urlInput.disabled = busy;
  quality.disabled = busy;
  audioFormat.disabled = busy;
  subtitles.disabled = busy;
  submit.querySelector(".cta__text").textContent = busy ? "Working…" : "Download";
}

function showStatus() {
  statusEl.hidden = false;
  fileLink.hidden = true;
  fileLink.removeAttribute("href");
  statusEl.dataset.state = "";
}

function updateProgress(data) {
  const pct = Math.round(Number(data.percent) || 0);
  statusMsg.textContent = data.message || "Working…";
  statusPct.textContent = `${pct}%`;
  barFill.style.width = `${pct}%`;

  const bits = [];
  if (data.speed) bits.push(data.speed);
  if (data.eta) bits.push(`ETA ${data.eta}`);
  statusDetail.textContent = bits.join(" · ");

  if (data.status === "done") {
    statusEl.dataset.state = "done";
    statusMsg.textContent = data.filename ? `Ready: ${data.filename}` : "Ready";
    statusDetail.textContent = "Download complete.";
    fileLink.hidden = false;
    fileLink.href = `/api/file/${data.jobId}`;
    fileLink.setAttribute("download", data.filename || "download");
  }

  if (data.status === "error") {
    statusEl.dataset.state = "error";
    statusMsg.textContent = "Couldn’t download";
    statusDetail.textContent = data.message || "Something went wrong.";
    barFill.style.width = "0%";
    statusPct.textContent = "";
  }
}

function watchProgress(jobId) {
  return new Promise((resolve) => {
    const source = new EventSource(`/api/progress/${jobId}`);

    source.onmessage = (event) => {
      let data;
      try {
        data = JSON.parse(event.data);
      } catch {
        return;
      }
      data.jobId = jobId;
      updateProgress(data);
      if (data.status === "done" || data.status === "error") {
        source.close();
        resolve(data);
      }
    };

    source.onerror = () => {
      source.close();
      updateProgress({
        status: "error",
        message: "Lost connection to the server.",
        percent: 0,
      });
      resolve({ status: "error" });
    };
  });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  showStatus();
  setBusy(true);
  updateProgress({ status: "queued", message: "Queued…", percent: 0 });

  try {
    const res = await fetch("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: urlInput.value.trim(),
        quality: quality.value,
        audio_format: audioFormat.value,
        subtitles: subtitles.checked,
      }),
    });

    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      updateProgress({
        status: "error",
        message: body.detail || "Request failed.",
        percent: 0,
      });
      return;
    }

    await watchProgress(body.job_id);
  } catch (err) {
    updateProgress({
      status: "error",
      message: err.message || "Network error.",
      percent: 0,
    });
  } finally {
    setBusy(false);
  }
});

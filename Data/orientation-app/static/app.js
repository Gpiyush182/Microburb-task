const fileInput = document.getElementById("file");
const drop = document.getElementById("drop");
const browse = document.getElementById("browse");
const upload = document.getElementById("upload");
const statusEl = document.getElementById("status");

let currentFile = null;

browse.addEventListener("click", () => fileInput.click());

fileInput.addEventListener("change", () => {
  if (fileInput.files.length) {
    currentFile = fileInput.files[0];
    statusEl.textContent = `Selected: ${currentFile.name}`;
    upload.disabled = false;
  }
});

drop.addEventListener("dragover", (e) => {
  e.preventDefault();
  drop.classList.add("dragover");
});
drop.addEventListener("dragleave", () => drop.classList.remove("dragover"));

drop.addEventListener("drop", (e) => {
  e.preventDefault();
  drop.classList.remove("dragover");
  if (e.dataTransfer.files.length) {
    currentFile = e.dataTransfer.files[0];
    fileInput.files = e.dataTransfer.files; // keep in sync
    statusEl.textContent = `Selected: ${currentFile.name}`;
    upload.disabled = false;
  }
});

upload.addEventListener("click", async () => {
  if (!currentFile) return;
  upload.disabled = true;
  statusEl.textContent = "Processing… this may take a minute for geocoding/OSM download.";

  try {
    const form = new FormData();
    form.append("file", currentFile);

    const res = await fetch("/process", { method: "POST", body: form });
    if (!res.ok) {
      const text = await res.text();
      throw new Error(text || "Server error");
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);

    const a = document.createElement("a");
    a.href = url;
    a.download = "property_orientation.csv";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);

    statusEl.innerHTML = `<span class="ok">✅ Downloaded property_orientation.csv</span>`;
  } catch (err) {
    statusEl.innerHTML = `<span class="err">❌ ${err.message || err}</span>`;
  } finally {
    upload.disabled = false;
  }
});

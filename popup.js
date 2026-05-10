chrome.storage.sync.get(["geminiApiKey"], (result) => {
  if (result.geminiApiKey) document.getElementById("geminiKey").value = result.geminiApiKey;
});

document.getElementById("saveBtn").addEventListener("click", () => {
  const key = document.getElementById("geminiKey").value.trim();
  if (!key) { showStatus("Gemini API key is required", "error"); return; }
  chrome.storage.sync.set({ geminiApiKey: key }, () => showStatus("Settings saved!", "success"));
});

document.getElementById("openPanel").addEventListener("click", async () => {
  try {
    const res = await chrome.runtime.sendMessage({ type: "OPEN_PANEL" });
    if (!res?.ok) { showStatus(res?.error || "Could not open panel", "error"); return; }
    window.close();
  } catch (err) { showStatus(err?.message || "Could not open panel", "error"); }
});

document.getElementById("openDashboard").addEventListener("click", () => {
  chrome.tabs.create({ url: "http://127.0.0.1:5175" });
});

function showStatus(msg, type) {
  const el = document.getElementById("status");
  el.textContent = msg;
  el.className = `status ${type}`;
  setTimeout(() => el.className = "status", 3000);
}

import { app } from "../../scripts/app.js";

function inEnglish() {
  try { return localStorage.getItem("metalens-language") === "en"; } catch { return false; }
}

const LABEL = inEnglish() ? "Open MetaLens (Shift+Click for a new window)" : "打开 MetaLens（Shift + 点击另开窗口）";
const ICON = '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 3l5 9m3-4H10m10 8-5-9m-3 14-5-9m-3 4h10M4 8l5 9"/><circle cx="12" cy="12" r="1"/></svg>';

function openInspector(event) {
  window.open(window.location.origin + "/metalens", event?.shiftKey ? "_blank" : "comfyui-metalens")?.focus();
}

async function modernMenu() {
  let version = window.__COMFYUI_FRONTEND_VERSION__;
  if (!version) {
    try {
      const response = await fetch("/system_stats");
      const { system } = await response.json();
      const installed = Array.isArray(system?.comfy_package_versions) ?
        system.comfy_package_versions.find((item) => item.name === "comfyui-frontend-package")?.installed : null;
      version = system?.comfyui_frontend_version ?? installed ?? system?.required_frontend_version;
    } catch {
      return true;
    }
  }
  const match = String(version).match(/^v?(\d+)\.(\d+)\.(\d+)/i);
  if (!match) return true;
  const [, major, minor, patch] = match.map(Number);
  return major > 1 || (major === 1 && (minor > 33 || (minor === 33 && patch >= 9)));
}

function legacyButton(attempt = 0) {
  const settings = app.menu?.settingsGroup?.element;
  if (!settings?.parentElement) {
    if (attempt < 120) requestAnimationFrame(() => legacyButton(attempt + 1));
    return;
  }
  if (document.getElementById("metalens-legacy-button")) return;
  const button = document.createElement("button");
  button.id = "metalens-legacy-button";
  button.type = "button";
  button.className = "comfyui-button comfyui-menu-mobile-collapse";
  button.title = LABEL;
  button.setAttribute("aria-label", LABEL);
  button.innerHTML = ICON;
  button.addEventListener("click", openInspector);
  settings.before(button);
}

function swapMenuIcon() {
  let queued = false;
  function decorate() {
    queued = false;
    for (const button of document.querySelectorAll('button[aria-label="' + LABEL + '"]')) {
      if (button.querySelector("svg[data-metalens-icon]")) continue;
      button.innerHTML = ICON;
      button.firstElementChild.dataset.metalensIcon = "";
    }
  }
  const observer = new MutationObserver(() => {
    if (!queued) {
      queued = true;
      requestAnimationFrame(decorate);
    }
  });
  observer.observe(document.body, { subtree: true, childList: true });
  decorate();
}

function notify(message, successful) {
  const toast = app.extensionManager?.toast;
  if (toast?.add) {
    toast.add({ severity: successful ? "success" : "warn", summary: "MetaLens", detail: message, life: 3500 });
    return;
  }
  const banner = document.createElement("div");
  banner.setAttribute("role", "status");
  banner.textContent = "MetaLens · " + message;
  Object.assign(banner.style, { position: "fixed", bottom: "16px", right: "16px", zIndex: "10000",
    color: "#edf3fe", background: "#182538", padding: "10px 14px", borderRadius: "8px" });
  document.body.append(banner);
  setTimeout(() => banner.remove(), 3500);
}

function connectBridge() {
  if (!("BroadcastChannel" in window)) return;
  const channel = new BroadcastChannel("comfyui-metalens-bridge");
  channel.onmessage = async ({ data }) => {
    if (data?.type !== "load_workflow") return;
    const { workflow, requestId, filename } = data;
    let successful = false;
    try {
      if (!workflow || !Array.isArray(workflow.nodes) || !Array.isArray(workflow.links)) {
        throw new Error("Invalid workflow");
      }
      if (typeof app.loadGraphData === "function") await app.loadGraphData(workflow);
      else if (typeof app.handleFile === "function") {
        await app.handleFile(new File([JSON.stringify(workflow)], "workflow.json", { type: "application/json" }));
      } else throw new Error("Workflow loader unavailable");
      successful = true;
    } catch {
      // Keep the inspector informed even if this frontend cannot load a graph.
    }
    channel.postMessage({ type: "workflow_loaded", requestId, success: successful });
    const labels = inEnglish() ? ["Workflow loaded", "Could not load this workflow"] : ["已载入工作流", "无法载入此工作流"];
    notify(successful && filename ? labels[0] + " · " + filename : labels[successful ? 0 : 1], successful);
  };
}

const useActionBar = await modernMenu();
const extension = {
  name: "MetaLens.Inspector",
  setup() {
    if (useActionBar) swapMenuIcon();
    else legacyButton();
    connectBridge();
  }
};
if (useActionBar) {
  extension.actionBarButtons = [{ icon: "icon-[lucide--aperture] size-4", tooltip: LABEL, onClick: openInspector }];
}
app.registerExtension(extension);

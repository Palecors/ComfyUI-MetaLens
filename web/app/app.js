import { language, t, toggleLanguage, translatePage } from "./i18n.js";
import { renderGraph } from "./graph.js";

const $ = (id) => document.getElementById(id);
const viewport = $("image-viewport");
const preview = $("preview-image");
const filmstrip = $("filmstrip");
const chunks = ["prompt", "workflow", "Comment", "parameters", "stealth", "exif"];
const history = [];
const jpegPngWebp = /^image\/(?:png|jpeg|webp)$/i;
const maxBytes = 64 * 1024 * 1024;
let active = null;
let tab = "overview";
let rawKey = null;
let rawQuery = "";
let disposeGraph;
let processing = false;
let stats;
let bridge;
try { bridge = new BroadcastChannel("comfyui-metalens-bridge"); } catch {}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(label, action, className = "quiet", symbol) {
  const node = el("button", className, symbol ?? t(label));
  node.type = "button";
  if (symbol) node.setAttribute("aria-label", t(label));
  node.addEventListener("click", action);
  return node;
}

function toast(message) {
  const node = el("div", "toast", message);
  $("toasts").append(node);
  setTimeout(() => node.remove(), 3800);
}

async function copy(value) {
  if (!value) return;
  try {
    if (!navigator.clipboard?.writeText) throw new Error();
    await navigator.clipboard.writeText(value);
    toast(t("copied"));
  } catch {
    const previous = document.activeElement;
    const area = el("textarea");
    area.value = value;
    area.style.cssText = "position:fixed;inset:0;opacity:0;pointer-events:none";
    document.body.append(area);
    area.select();
    let copied = false;
    try { copied = document.execCommand("copy"); } catch {}
    area.remove();
    previous?.focus({ preventScroll: true });
    toast(t(copied ? "copied" : "copyFailed"));
  }
}

async function api(path, options) {
  const response = await fetch("/api/metalens/" + path, options);
  const result = await response.json();
  if (!response.ok || !result.success) throw new Error(result.error ?? "failed");
  return result;
}

function setStats(next) {
  stats = next;
  $("index-count").textContent = stats?.total ?? "—";
  $("refresh").title = stats ? t("modelCount", stats) : t("refresh");
}

async function processFiles() {
  if (processing) return;
  processing = true;
  try {
    let item;
    while ((item = history.find((entry) => entry.pending))) {
      item.pending = false;
      item.controller = new AbortController();
      const form = new FormData();
      form.append("file", item.file);
      try {
        item.result = await api("inspect", { method: "POST", body: form, signal: item.controller.signal });
        item.error = null;
      } catch (error) {
        if (error.name !== "AbortError" && !item.result) {
          item.error = ["invalid_image", "invalid_upload", "file_too_large"].includes(error.message) ?
            error.message : "failed";
        }
      } finally {
        item.controller = null;
      }
      if (active === item) render();
    }
  } finally {
    processing = false;
  }
}

function addFiles(files) {
  const entries = [];
  for (const file of files) {
    if (!(jpegPngWebp.test(file.type) || /\.(png|jpe?g|webp)$/i.test(file.name))) {
      toast(t("invalid_image"));
      continue;
    }
    if (file.size > maxBytes) {
      toast(t("file_too_large"));
      continue;
    }
    entries.push({ file, url: URL.createObjectURL(file), pending: true });
  }
  if (!entries.length) return;
  history.push(...entries);
  activate(entries[0]);
  processFiles();
}

function activate(item) {
  if (active !== item) {
    rawKey = null;
    rawQuery = "";
    active = item;
    resetImage();
  }
  render();
  filmstrip.querySelector(".selected")?.scrollIntoView({ block: "nearest", inline: "nearest" });
}

function closeFile(item) {
  const index = history.indexOf(item);
  history.splice(index, 1);
  item.controller?.abort();
  URL.revokeObjectURL(item.url);
  activate(active === item ? history[Math.min(index, history.length - 1)] ?? null : active);
}

function renderHistory() {
  filmstrip.replaceChildren();
  $("clear").hidden = !history.length;
  if (!history.length) filmstrip.append(el("span", "history-empty", t("noFiles")));
  for (const item of history) {
    const tile = el("div", "film-item" + (item === active ? " selected" : ""));
    const pick = el("button", "film-pick");
    pick.type = "button";
    pick.title = item.file.name;
    pick.setAttribute("aria-pressed", item === active);
    pick.addEventListener("click", () => activate(item));
    const image = el("img");
    image.alt = "";
    image.src = item.url;
    pick.append(image, el("span", null, item.file.name));
    const remove = button("close", () => closeFile(item), "film-close", "×");
    remove.setAttribute("aria-label", t("removeFile", { name: item.file.name }));
    tile.append(pick, remove);
    filmstrip.append(tile);
  }
}

function displaySize(bytes) {
  const number = new Intl.NumberFormat(language, { maximumFractionDigits: 1 });
  if (bytes >= 1024 ** 2) return number.format(bytes / 1024 ** 2) + " MiB";
  if (bytes >= 1024) return number.format(bytes / 1024) + " KiB";
  return number.format(bytes) + " B";
}

function renderPreview(result) {
  $("dropzone").hidden = Boolean(active);
  preview.hidden = $("image-tools").hidden = !active;
  viewport.classList.toggle("has-image", Boolean(active));
  preview.alt = active?.file.name ?? t("imageAlt");
  if (active && preview.getAttribute("src") !== active.url) preview.src = active.url;
  if (!active) preview.removeAttribute("src");
  const engine = $("engine");
  engine.hidden = !result;
  engine.dataset.engine = result?.engine ?? "";
  engine.textContent = result?.engine === "none" ? t("noMetadata") : result?.engine_label ?? "";
  const meta = $("image-meta");
  meta.replaceChildren();
  meta.hidden = !active;
  if (active) {
    const info = result?.image;
    meta.append(el("span", "image-name", active.file.name));
    if (info) meta.append(chip(info.width + " × " + info.height), chip(info.format));
    meta.append(chip(displaySize(active.file.size)));
  }
  const available = { "copy-prompt": result?.positive, "copy-lora": result?.lora_manager_syntax,
    download: result?.workflow_json, send: result?.workflow_json };
  for (const btn of document.querySelectorAll("[data-action]")) btn.disabled = !available[btn.dataset.action];
}

function chip(text, className = "") {
  return el("span", ("chip " + className).trim(), text);
}

function status(item) {
  const key = item.local_status ?? "unknown";
  const badge = chip(t(key), "local-" + key);
  if (item.local_path) badge.title = item.local_path;
  return badge;
}

function card(parent, title, action) {
  const section = el("section", "card");
  const heading = el("header", "section-heading");
  heading.append(el("h3", null, t(title)));
  if (action) heading.append(action);
  section.append(heading);
  parent.append(section);
  return section;
}

function entries(parent, models, isLora) {
  const list = el("div", "data-list");
  for (const model of models) {
    const row = el("div", "entry");
    const name = el("strong", "entry-name", model.name);
    name.title = model.local_path ?? model.name;
    if (!isLora) row.append(chip(t(model.category)));
    row.append(name);
    if (isLora) {
      const mChip = chip("M " + model.strength_model);
      mChip.title = t("modelStrength");
      const cChip = chip("CLIP " + model.strength_clip);
      cChip.title = t("clipStrength");
      row.append(mChip, cChip);
    }
    row.append(status(model));
    list.append(row);
  }
  parent.append(list);
}

function timeline(section, stages) {
  const list = el("ol", "timeline");
  for (const stage of stages) {
    const item = el("li", "stage");
    const header = el("div", "inline");
    header.append(chip(t(stage.type)), el("strong", null, stage.class_type));
    if (stage.node_id) header.append(chip("#" + stage.node_id));
    const data = el("div", "inline");
    if (stage.width && stage.height) data.append(chip(stage.width + " × " + stage.height));
    for (const key of ["sampler", "scheduler", "steps", "cfg", "seed", "denoise", "scale_by",
      "upscale_method", "start_at_step", "end_at_step"]) {
      if (stage[key] !== undefined) data.append(chip(t(key) + " " + stage[key]));
    }
    item.append(header);
    if (data.childElementCount) item.append(data);
    list.append(item);
  }
  section.append(list);
}

function promptBox(parent, label, value, zeroed = false) {
  const box = el("div", "prompt-box");
  const header = el("div", "section-heading");
  const details = el("div", "inline");
  const chars = Array.from(value).length;
  const words = typeof Intl.Segmenter === "function" ?
    Array.from(new Intl.Segmenter(language, { granularity: "word" }).segment(value))
      .reduce((count, part) => count + Number(part.isWordLike), 0) :
    (value.trim().match(/\S+/g) ?? []).length;
  details.append(chip(t("counts", { chars, words })));
  if (value) details.append(button("copy", () => copy(value)));
  header.append(el("h4", null, t(label)), details);
  box.append(header);
  if (zeroed) box.append(el("p", "muted", t("negativeZeroed")));
  if (value) box.append(el("p", "prompt-text", value));
  parent.append(box);
}

function radar(centers) {
  const svgNS = "http://www.w3.org/2000/svg";
  const plot = document.createElementNS(svgNS, "svg");
  plot.classList.add("radar");
  plot.setAttribute("viewBox", "0 0 72 72");
  plot.setAttribute("role", "img");
  const coordinates = centers.map(({ x, y }) => "(" + x + ", " + y + ")").join(" · ");
  plot.setAttribute("aria-label", coordinates);
  const title = document.createElementNS(svgNS, "title");
  title.textContent = coordinates;
  const grid = document.createElementNS(svgNS, "path");
  grid.setAttribute("d", "M8 36h56M36 8v56M8 8h56v56H8z");
  plot.append(title, grid);
  for (const { x, y } of centers) {
    const point = document.createElementNS(svgNS, "circle");
    point.setAttribute("cx", 8 + Number(x) * 56);
    point.setAttribute("cy", 8 + Number(y) * 56);
    point.setAttribute("r", 3.5);
    plot.append(point);
  }
  return plot;
}

function characterCards(section, group, characters) {
  if (!characters.length) return;
  section.append(el("h4", null, t(group)));
  for (const [index, character] of characters.entries()) {
    const box = el("div", "prompt-box caption-card");
    const text = el("div");
    const header = el("div", "section-heading");
    header.append(chip(t("character", { index: index + 1 })), button("copy", () => copy(character.caption)));
    text.append(header, el("p", "prompt-text", character.caption));
    box.append(text);
    if (character.centers.length) box.append(radar(character.centers));
    section.append(box);
  }
}

function empty(key, subtitle) {
  const state = el("div", "empty-state");
  state.append(el("h3", null, t(key)));
  if (subtitle) state.append(el("p", null, t(subtitle)));
  return state;
}

function overview(container, result) {
  container.replaceChildren();
  for (const warning of result.diagnostics) {
    container.append(el("div", "notice", warning[language] ?? warning.en));
  }
  if (result.models.length) entries(card(container, "models"), result.models, false);
  if (result.loras.length || result.trigger_words.length) {
    const section = card(container, "loras", result.lora_manager_syntax ?
      button("copyLora", () => copy(result.lora_manager_syntax)) : null);
    for (const activeState of [true, false]) {
      const models = result.loras.filter((item) => item.active === activeState);
      if (!models.length) continue;
      section.append(el("h4", null, t(activeState ? "active" : "inactive") + " · " + models.length));
      entries(section, models, true);
    }
    if (result.trigger_words.length) {
      section.append(el("h4", null, t("triggers")));
      const words = el("div", "inline");
      words.append(...result.trigger_words.map((word) => chip(word, "trigger")));
      section.append(words);
    }
  }
  if (result.pipeline.length) timeline(card(container, "pipeline"), result.pipeline);
  if (result.positive || result.negative || result.negative_zeroed || result.novelai) {
    const section = card(container, "prompts");
    promptBox(section, "positive", result.positive);
    promptBox(section, "negative", result.negative, result.negative_zeroed);
    if (result.novelai) {
      const { base_caption, characters, negative_characters } = result.novelai;
      if (base_caption) promptBox(section, "baseCaption", base_caption);
      characterCards(section, "characters", characters);
      characterCards(section, "negativeCharacters", negative_characters);
    }
  }
  if (Object.keys(result.params).length) {
    const list = el("dl", "key-values");
    for (const [key, value] of Object.entries(result.params)) {
      list.append(el("dt", null, t(key)), el("dd", null, typeof value === "object" ? JSON.stringify(value) : String(value)));
    }
    card(container, "parameters").append(list);
  }
}


const JSON_TOKENS = /("(?:\\.|[^"\\])*")(\s*:)?|\b(?:true|false|null)\b|-?\b\d+(?:\.\d+)?(?:e[+-]?\d+)?\b/gi;

function colorJson(target, value, matches) {
  const fragment = document.createDocumentFragment();
  const tokens = value.matchAll(JSON_TOKENS);
  let position = 0;
  let count = 0;
  for (const token of tokens) {
    if (count++ >= 16000) break;
    fragment.append(value.slice(position, token.index));
    const kind = token[2] ? "key" : token[1] ? "string" : /^[-\d]/.test(token[0]) ? "number" : "literal";
    fragment.append(el("span", "json-" + kind, token[0]));
    position = token.index + token[0].length;
  }
  fragment.append(value.slice(position));
  if (matches) {
    // Walk text nodes after coloring so search hits retain their token styling.
    const walker = document.createTreeWalker(fragment, NodeFilter.SHOW_TEXT);
    const texts = [];
    while (walker.nextNode()) texts.push(walker.currentNode);
    let marked = 0;
    const maxMarks = 2000;
    for (const text of texts) {
      if (marked >= maxMarks) break;
      const hits = [...text.data.matchAll(matches)];
      if (!hits.length) continue;
      const replacement = document.createDocumentFragment();
      let start = 0;
      for (const hit of hits) {
        if (marked >= maxMarks) break;
        replacement.append(text.data.slice(start, hit.index), el("mark", null, hit[0]));
        start = hit.index + hit[0].length;
        marked++;
      }
      replacement.append(text.data.slice(start));
      text.replaceWith(replacement);
    }
  }
  target.replaceChildren(fragment);
}

function rawView(container, data) {
  const available = chunks.filter((key) => data[key] !== undefined);
  if (!available.length) {
    container.replaceChildren(empty("noRaw"));
    return;
  }
  if (!available.includes(rawKey)) rawKey = available[0];
  const wrapper = el("div", "raw-view");
  const tabs = el("div", "inline");
  for (const key of available) {
    const chunk = button(key, () => {
      rawKey = key;
      rawView(container, data);
      container.querySelector('[aria-pressed="true"]')?.focus();
    }, "quiet chunk-button mono");
    chunk.setAttribute("aria-pressed", key === rawKey);
    tabs.append(chunk);
  }
  const value = typeof data[rawKey] === "string" ? data[rawKey] : JSON.stringify(data[rawKey], null, 2);
  const tools = el("div", "inline");
  const search = el("input", "search");
  search.type = "search";
  search.placeholder = t("searchRaw");
  search.setAttribute("aria-label", t("searchRaw"));
  search.value = rawQuery;
  const count = el("span", "chip");
  count.setAttribute("role", "status");
  tools.append(search, count, button("copy", () => copy(value)));
  const code = el("pre", "json-code");
  code.tabIndex = 0;
  wrapper.append(tabs, tools, code);
  const limit = 2_000_000;
  if (value.length > limit) wrapper.append(el("p", "muted", t("rawTruncated")));
  container.replaceChildren(wrapper);

  function update() {
    rawQuery = search.value;
    const pattern = rawQuery ? new RegExp(rawQuery.replace(/[.*+?^$(){}[\]\\]/g, "\\$&"), "giu") : null;
    let previewValue = value.slice(0, limit);
    count.hidden = !pattern;
    if (pattern) {
      let total = 0;
      for (const unused of value.matchAll(pattern)) total++;
      count.textContent = t("matches", { count: total });
      previewValue = previewValue.split("\n").filter((line) => line.search(pattern) >= 0).slice(0, 2000).join("\n");
    }
    colorJson(code, previewValue, pattern);
  }
  let pending;
  search.addEventListener("input", () => {
    rawQuery = search.value;
    clearTimeout(pending);
    pending = setTimeout(() => { if (search.isConnected) update(); }, 80);
  });
  update();
}

function renderDetails(result) {
  const frame = $("view-" + tab);
  disposeGraph?.();
  disposeGraph = null;
  if (!active) frame.replaceChildren(empty("emptyTitle", "emptyHint"));
  else if (!result && active.error) frame.replaceChildren(el("div", "notice error", t(active.error)));
  else if (!result) frame.replaceChildren(empty("loading"));
  else if (tab === "overview") overview(frame, result);
  else if (tab === "workflow") {
    if (result.graph?.nodes.length) disposeGraph = renderGraph(frame, result.graph);
    else frame.replaceChildren(empty("noGraph"));
  } else if (tab === "raw") rawView(frame, result.raw);
}

function render() {
  renderHistory();
  renderPreview(active?.result);
  renderDetails(active?.result);
}

function selectTab(name) {
  tab = name;
  for (const node of document.querySelectorAll("[data-tab]")) {
    const current = node.dataset.tab === tab;
    node.setAttribute("aria-selected", current);
    node.tabIndex = current ? 0 : -1;
    $("view-" + node.dataset.tab).hidden = !current;
  }
  renderDetails(active?.result);
}

const tabs = [...document.querySelectorAll("[data-tab]")];
tabs.forEach((node, index) => {
  node.addEventListener("click", () => selectTab(node.dataset.tab));
  node.addEventListener("keydown", (event) => {
    const indexByKey = { ArrowLeft: (index + tabs.length - 1) % tabs.length,
      ArrowRight: (index + 1) % tabs.length, Home: 0, End: tabs.length - 1 };
    if (!Object.hasOwn(indexByKey, event.key)) return;
    event.preventDefault();
    const next = tabs[indexByKey[event.key]];
    selectTab(next.dataset.tab);
    next.focus();
  });
});

function downloadWorkflow(item) {
  const url = URL.createObjectURL(new Blob([item.result.workflow_json], { type: "application/json" }));
  const anchor = el("a");
  anchor.href = url;
  anchor.download = item.file.name.replace(/\.[^.]+$/, "") + ".workflow.json";
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

let bridgeRequest = 0;
function sendWorkflow(item) {
  if (!bridge) return toast(t("bridgeUnavailable"));
  let workflow;
  try {
    workflow = JSON.parse(item.result.workflow_json);
  } catch {
    toast(t("workflowFailed"));
    return;
  }
  const requestId = Date.now() + "-" + (++bridgeRequest);
  const timeout = setTimeout(() => {
    bridge.removeEventListener("message", acknowledge);
    toast(t("bridgeUnavailable"));
  }, 4500);
  function acknowledge({ data }) {
    if (data?.type !== "workflow_loaded" || data.requestId !== requestId) return;
    clearTimeout(timeout);
    bridge.removeEventListener("message", acknowledge);
    toast(t(data.success ? "sent" : "workflowFailed"));
  }
  bridge.addEventListener("message", acknowledge);
  try {
    bridge.postMessage({ type: "load_workflow", workflow, filename: item.file.name, requestId });
  } catch {
    clearTimeout(timeout);
    bridge.removeEventListener("message", acknowledge);
    toast(t("workflowFailed"));
  }
}

const actions = {
  "copy-prompt": (item) => copy(item.result.positive),
  "copy-lora": (item) => copy(item.result.lora_manager_syntax),
  download: downloadWorkflow,
  send: sendWorkflow
};
for (const btn of document.querySelectorAll("[data-action]")) {
  btn.addEventListener("click", () => { if (active?.result) actions[btn.dataset.action](active); });
}

let imageX = 0, imageY = 0, imageScale = 1, imagePointer;
function paintImage() {
  preview.style.transform = "translate(" + imageX + "px," + imageY + "px) scale(" + imageScale + ")";
  $("image-scale").textContent = Math.round(imageScale * 100) + "%";
}
function resetImage() {
  imageScale = 1;
  imageX = imageY = 0;
  paintImage();
}
function zoomImage(factor, clientX, clientY) {
  const { left, top, width, height } = viewport.getBoundingClientRect();
  const x = clientX === undefined ? 0 : clientX - left - width / 2;
  const y = clientY === undefined ? 0 : clientY - top - height / 2;
  const next = Math.min(10, Math.max(.2, imageScale * factor));
  imageX = x - (x - imageX) * next / imageScale;
  imageY = y - (y - imageY) * next / imageScale;
  imageScale = next;
  paintImage();
}
viewport.addEventListener("dblclick", (event) => { if (!event.target.closest("button")) resetImage(); });
viewport.addEventListener("wheel", (event) => {
  if (!active) return;
  event.preventDefault();
  zoomImage(event.deltaY < 0 ? 1.15 : 1 / 1.15, event.clientX, event.clientY);
}, { passive: false });
viewport.addEventListener("pointerdown", (event) => {
  if (!active || event.button !== 0 || event.target.closest("button")) return;
  imagePointer = { id: event.pointerId, x: event.clientX, y: event.clientY };
  viewport.setPointerCapture(event.pointerId);
  viewport.classList.add("is-panning");
});
viewport.addEventListener("pointermove", (event) => {
  if (imagePointer?.id !== event.pointerId) return;
  imageX += event.clientX - imagePointer.x;
  imageY += event.clientY - imagePointer.y;
  imagePointer.x = event.clientX;
  imagePointer.y = event.clientY;
  paintImage();
});
viewport.addEventListener("lostpointercapture", () => {
  imagePointer = undefined;
  viewport.classList.remove("is-panning");
});
for (const node of document.querySelectorAll("[data-image-zoom]")) {
  const kind = node.dataset.imageZoom;
  node.addEventListener("click", () => kind === "reset" ? resetImage() : zoomImage(kind === "in" ? 1.25 : .8));
}

for (const id of ["upload", "dropzone"]) $(id).addEventListener("click", () => $("files").click());
$("files").addEventListener("change", (event) => {
  addFiles(event.target.files);
  event.target.value = "";
});
$("clear").addEventListener("click", () => {
  for (const item of history.splice(0)) {
    item.controller?.abort();
    URL.revokeObjectURL(item.url);
  }
  activate(null);
});

let dragDepth = 0;
const hasFiles = (event) => event.dataTransfer?.types.includes("Files");
window.addEventListener("dragenter", (event) => {
  if (!hasFiles(event)) return;
  event.preventDefault();
  dragDepth++;
  $("drag-overlay").hidden = false;
});
window.addEventListener("dragover", (event) => {
  if (hasFiles(event)) {
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  }
});
window.addEventListener("dragleave", (event) => {
  if (hasFiles(event) && --dragDepth <= 0) {
    dragDepth = 0;
    $("drag-overlay").hidden = true;
  }
});
window.addEventListener("drop", (event) => {
  if (!hasFiles(event)) return;
  event.preventDefault();
  dragDepth = 0;
  $("drag-overlay").hidden = true;
  addFiles(event.dataTransfer.files);
});
window.addEventListener("paste", (event) => {
  const files = event.clipboardData?.files;
  if (files?.length) {
    event.preventDefault();
    addFiles(files);
  }
});

$("language").addEventListener("click", () => {
  toggleLanguage();
  setStats(stats);
  render();
});
$("refresh").addEventListener("click", async (event) => {
  const target = event.currentTarget;
  target.disabled = true;
  try {
    const result = await api("refresh-index", { method: "POST" });
    setStats(result.stats);
    for (const item of history) {
      if (item.result?.models.length || item.result?.loras.length) item.pending = true;
    }
    processFiles();
    toast(t("refreshed"));
  } catch {
    toast(t("refreshFailed"));
  } finally {
    target.disabled = false;
  }
});

translatePage();
render();
api("health").then((result) => { if (!stats) setStats(result.stats); }).catch(() => {});

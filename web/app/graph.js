import { t } from "./i18n.js";

const SVG = "http://www.w3.org/2000/svg";
const createSvg = (tag, attrs = {}, text) => {
  const element = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  if (text !== undefined) element.textContent = text;
  return element;
};

function html(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function control(label, action, symbol = t(label)) {
  const button = html("button", "quiet", symbol);
  button.title = t(label);
  button.setAttribute("aria-label", t(label));
  button.addEventListener("click", action);
  return button;
}

export function renderGraph(container, graph) {
  const toolbar = html("div", "graph-toolbar");
  const search = html("input", "search");
  search.type = "search";
  search.placeholder = t("searchNodes");
  search.setAttribute("aria-label", t("searchNodes"));
  const scaleLabel = html("span", "chip");
  toolbar.append(control("fit", fit), control("reset", reset),
    control("zoomOut", () => zoom(.8), "−"), control("zoomIn", () => zoom(1.25), "+"), scaleLabel, search);

  const layout = html("div", "graph-layout");
  const scene = createSvg("svg", { class: "graph-scene", "aria-label": t("workflow") });
  const world = createSvg("g");
  const drawer = html("aside", "node-inspector");
  drawer.hidden = true;
  const footer = html("div", "graph-footer");
  footer.textContent = [t(graph.source === "workflow" ? "graphNative" : "graphAuto"),
    t("graphCount", { nodes: graph.nodes.length, links: graph.links.length })].join(" · ");
  scene.append(world);
  layout.append(scene, drawer);
  container.replaceChildren(toolbar, layout, footer);

  let x = 0, y = 0, scale = 1, pointer, selected;
  const boxes = new Map();
  const elements = new Map();
  const edges = [];
  const bounds = [Infinity, Infinity, -Infinity, -Infinity];
  for (const node of graph.nodes) {
    const [left, top] = node.pos;
    const w = Math.max(130, node.size[0]);
    const h = Math.max(62, node.size[1]);
    boxes.set(node.id, { left, top, w, h });
    bounds[0] = Math.min(bounds[0], left);
    bounds[1] = Math.min(bounds[1], top);
    bounds[2] = Math.max(bounds[2], left + w);
    bounds[3] = Math.max(bounds[3], top + h);
  }
  for (const group of graph.groups ?? []) {
    const box = group?.bounding;
    if (!Array.isArray(box) || box.length < 4 || !box.every(Number.isFinite)) continue;
    const [left, top, w, h] = box;
    const frame = createSvg("g", { class: "graph-group" });
    frame.append(createSvg("rect", { x: left, y: top, width: Math.max(0, w), height: Math.max(0, h), rx: 9 }),
      createSvg("text", { x: left + 10, y: top + 22, "font-size": 15 }, group.title ?? ""));
    world.append(frame);
  }
  for (const link of graph.links) {
    const from = boxes.get(link.source);
    const to = boxes.get(link.target);
    if (!from || !to) continue;
    const x1 = from.left + from.w, x2 = to.left;
    const y1 = from.top + Math.min(from.h - 10, 40 + (Number(link.source_slot) || 0) * 9);
    const y2 = to.top + Math.min(to.h - 10, 40 + (Number(link.target_slot) || 0) * 9);
    const bend = Math.max(38, Math.abs(x2 - x1) * .45);
    const edge = createSvg("path", { class: "graph-link", d: 'M' + x1 + ' ' + y1 + ' C' + (x1 + bend) + ' ' + y1 +
      ' ' + (x2 - bend) + ' ' + y2 + ' ' + x2 + ' ' + y2 });
    edges.push({ edge, link });
    world.append(edge);
  }
  for (const node of graph.nodes) {
    const { left, top, w, h } = boxes.get(node.id);
    const entry = createSvg("g", { class: "graph-node " + node.category, tabindex: 0, role: "button",
      "aria-label": node.title + " #" + node.id, transform: "translate(" + left + " " + top + ")" });
    const visibleTitle = Array.from(node.title);
    const chars = Math.max(12, Math.floor((w - 24) / 8));
    entry.append(createSvg("rect", { class: "frame", width: w, height: h, rx: 8 }),
      createSvg("rect", { class: "header", x: 1, y: 1, width: w - 2, height: 30, rx: 7 }),
      createSvg("title", {}, node.title),
      createSvg("text", { x: 10, y: 21, "font-size": 14 },
        visibleTitle.length > chars ? visibleTitle.slice(0, chars - 1).join("") + "…" : node.title),
      createSvg("text", { x: 10, y: 49, class: "node-subtitle", "font-size": 12 }, t(node.category) + " · #" + node.id));
    entry.addEventListener("click", () => inspect(node));
    entry.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        inspect(node);
      }
    });
    elements.set(node.id, entry);
    world.append(entry);
  }

  function inspect(node) {
    elements.get(selected)?.classList.remove("selected");
    selected = node.id;
    elements.get(selected).classList.add("selected");
    const header = html("div", "section-heading");
    header.append(html("h3", null, t("inspector")), control("close", () => {
      drawer.hidden = true;
      elements.get(selected)?.classList.remove("selected");
      elements.get(selected)?.focus();
      selected = undefined;
    }, "×"));
    drawer.replaceChildren(header, html("h3", null, node.title),
      html("span", "muted mono", node.type + " · #" + node.id));
    for (const [label, value] of [["inputs", node.inputs_summary], ["widgets", node.widgets_values]]) {
      drawer.append(html("h4", null, t(label)), html("pre", "json-code", JSON.stringify(value, null, 2)));
    }
    drawer.hidden = false;
    header.querySelector("button").focus({ preventScroll: true });
  }

  function paint() {
    world.setAttribute("transform", "translate(" + x + " " + y + ") scale(" + scale + ")");
    scaleLabel.textContent = Math.round(scale * 100) + "%";
  }

  function fit() {
    const { width, height } = scene.getBoundingClientRect();
    if (width < 40 || height < 40) return;
    const w = bounds[2] - bounds[0], h = bounds[3] - bounds[1];
    scale = Math.min(1.35, Math.max(.01, Math.min((width - 36) / w, (height - 36) / h)));
    x = (width - w * scale) / 2 - bounds[0] * scale;
    y = (height - h * scale) / 2 - bounds[1] * scale;
    paint();
  }

  function reset() {
    scale = 1;
    x = 18 - bounds[0];
    y = 18 - bounds[1];
    paint();
  }

  function zoom(factor, clientX, clientY) {
    const rect = scene.getBoundingClientRect();
    const px = clientX === undefined ? rect.width / 2 : clientX - rect.left;
    const py = clientY === undefined ? rect.height / 2 : clientY - rect.top;
    const next = Math.min(4, Math.max(.01, scale * factor));
    x = px - (px - x) * next / scale;
    y = py - (py - y) * next / scale;
    scale = next;
    paint();
  }

  search.addEventListener("input", () => {
    const query = search.value.trim().toLocaleLowerCase();
    const matches = new Set();
    for (const node of graph.nodes) {
      const match = [node.id, node.title, node.type].join(" ").toLocaleLowerCase().includes(query);
      if (match) matches.add(node.id);
      elements.get(node.id).classList.toggle("graph-dim", !match);
    }
    for (const { edge, link } of edges) {
      edge.classList.toggle("graph-dim", !(matches.has(link.source) && matches.has(link.target)));
    }
  });
  scene.addEventListener("wheel", (event) => {
    event.preventDefault();
    zoom(event.deltaY < 0 ? 1.15 : 1 / 1.15, event.clientX, event.clientY);
  }, { passive: false });
  scene.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || event.target.closest(".graph-node")) return;
    pointer = { id: event.pointerId, x: event.clientX, y: event.clientY };
    scene.setPointerCapture(pointer.id);
    scene.classList.add("is-panning");
  });
  scene.addEventListener("pointermove", (event) => {
    if (pointer?.id !== event.pointerId) return;
    x += event.clientX - pointer.x;
    y += event.clientY - pointer.y;
    pointer.x = event.clientX;
    pointer.y = event.clientY;
    paint();
  });
  scene.addEventListener("lostpointercapture", () => {
    pointer = undefined;
    scene.classList.remove("is-panning");
  });
  const observer = new ResizeObserver(([entry]) => {
    if (entry.contentRect.width && !scaleLabel.textContent) fit();
  });
  observer.observe(scene);
  fit();
  return () => observer.disconnect();
}

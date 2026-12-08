const messages = {
  "zh-CN": {
    subtitle: "图像元数据检查器", upload: "上传图片", refresh: "刷新本地索引",
    back: "返回 ComfyUI", history: "会话历史", clear: "清空", preview: "图像预览",
    dropTitle: "拖入或选择图片", dropHint: "支持批量打开 PNG、JPEG、WebP",
    copyPositive: "复制正向提示词", copyLora: "复制 LoRA 字符串", download: "下载工作流",
    send: "发送到 ComfyUI", overview: "概览", workflow: "工作流", raw: "原始数据",
    inspectViews: "检查视图", dragOverlay: "松开即可检查图片", close: "关闭",
    noFiles: "暂无图片", emptyTitle: "打开图片查看生成信息",
    emptyHint: "查看提示词、模型、采样过程和工作流。", noMetadata: "无元数据",
    loading: "正在检查图片…", found: "本地已找到", missing: "本地缺失", unknown: "未建立索引",
    models: "基础模型", loras: "LoRA", active: "已启用", inactive: "已禁用",
    clipStrength: "CLIP 强度", modelStrength: "模型强度", triggers: "触发词",
    pipeline: "采样流程", prompts: "提示词", positive: "正向提示词", negative: "负向提示词",
    copy: "复制", negativeZeroed: "负向条件已由 ConditioningZeroOut 清零",
    counts: "{chars} 字符 / {words} 词", baseCaption: "基础画师 / 风格提示词",
    characters: "角色提示词", negativeCharacters: "角色负向提示词", character: "角色 {index}",
    parameters: "生成参数", dimensions: "分辨率", sampler: "采样器", scheduler: "调度器",
    steps: "步数", cfg: "CFG", seed: "种子", denoise: "降噪", scale_by: "缩放倍率",
    upscale_method: "缩放算法", start_at_step: "起始步", end_at_step: "结束步",
    resolution: "初始分辨率", upscale: "放大", detailer: "细节修复", seedvr2: "SeedVR2",
    unet: "扩散模型", checkpoint: "主模型", clip: "文本编码器", vae: "VAE", upscaler: "放大模型",
    noGraph: "未找到工作流图", noRaw: "未找到可显示的原始元数据",
    fit: "适应视图", reset: "原始比例", zoomIn: "放大", zoomOut: "缩小", imageReset: "重置图像缩放",
    searchNodes: "搜索节点…", graphAuto: "从提示词重建", graphNative: "原生工作流",
    graphCount: "{nodes} 个节点 · {links} 条连线", inspector: "节点检查器",
    inputs: "输入", widgets: "控件值", loader: "加载器", lora: "LoRA", prompt: "提示词",
    output: "输出", other: "节点", searchRaw: "搜索原始数据…", matches: "{count} 处匹配",
    rawTruncated: "大块数据仅显示前 200 万字符。复制操作将使用完整内容。",
    copied: "已复制到剪贴板", copyFailed: "无法写入剪贴板",
    refreshed: "本地索引已刷新", sent: "工作流已载入 ComfyUI",
    bridgeUnavailable: "请打开同源的 ComfyUI 页面后再发送工作流。",
    workflowFailed: "ComfyUI 无法载入此工作流。", failed: "检查失败，请重试。",
    invalid_image: "无法读取图片。请使用有效的 PNG、JPEG 或 WebP。",
    file_too_large: "单张图片不能超过 64 MiB。",
    invalid_upload: "上传数据不完整。", popBlocked: "浏览器拦截了新窗口。",
    refreshFailed: "无法刷新本地索引。", modelCount: "索引中有 {total} 个模型",
    imageAlt: "正在检查的图片", removeFile: "关闭 {name}", statusFor: "{name} · {status}"
  },
  en: {
    subtitle: "Image metadata inspector", upload: "Upload images", refresh: "Refresh local index",
    back: "Back to ComfyUI", history: "Session history", clear: "Clear", preview: "Image preview",
    dropTitle: "Drop or choose images", dropHint: "Open PNG, JPEG, and WebP files in batches",
    copyPositive: "Copy positive prompt", copyLora: "Copy LoRA string", download: "Download workflow",
    send: "Send to ComfyUI", overview: "Overview", workflow: "Workflow", raw: "Raw data",
    inspectViews: "Inspector views", dragOverlay: "Drop to inspect images", close: "Close",
    noFiles: "No images yet", emptyTitle: "Open an image to inspect its settings",
    emptyHint: "See prompts, models, sampling stages, and workflows.", noMetadata: "No metadata",
    loading: "Inspecting image…", found: "Found locally", missing: "Missing locally", unknown: "Unindexed",
    models: "Base models", loras: "LoRAs", active: "Active", inactive: "Inactive",
    clipStrength: "CLIP strength", modelStrength: "Model strength", triggers: "Trigger words",
    pipeline: "Sampling pipeline", prompts: "Prompts", positive: "Positive prompt", negative: "Negative prompt",
    copy: "Copy", negativeZeroed: "Negative conditioning was zeroed by ConditioningZeroOut",
    counts: "{chars} characters / {words} words", baseCaption: "Base artist / style caption",
    characters: "Character captions", negativeCharacters: "Negative character captions", character: "Character {index}",
    parameters: "Generation parameters", dimensions: "Resolution", sampler: "Sampler", scheduler: "Scheduler",
    steps: "Steps", cfg: "CFG", seed: "Seed", denoise: "Denoise", scale_by: "Scale factor",
    upscale_method: "Scale method", start_at_step: "Start step", end_at_step: "End step",
    resolution: "Initial resolution", upscale: "Upscale", detailer: "Detailer", seedvr2: "SeedVR2",
    unet: "Diffusion model", checkpoint: "Checkpoint", clip: "Text encoder", vae: "VAE", upscaler: "Upscaler",
    noGraph: "No workflow graph found", noRaw: "No raw metadata to display",
    fit: "Fit view", reset: "Reset 1:1", zoomIn: "Zoom in", zoomOut: "Zoom out", imageReset: "Reset image zoom",
    searchNodes: "Search nodes…", graphAuto: "Reconstructed from prompt", graphNative: "Native workflow",
    graphCount: "{nodes} nodes · {links} links", inspector: "Node inspector",
    inputs: "Inputs", widgets: "Widget values", loader: "Loader", lora: "LoRA", prompt: "Prompt",
    output: "Output", other: "Node", searchRaw: "Search raw data…", matches: "{count} matches",
    rawTruncated: "Preview shows the first 2 million characters. Copy includes the full content.",
    copied: "Copied to clipboard", copyFailed: "Could not write to the clipboard",
    refreshed: "Local index refreshed", sent: "Workflow loaded in ComfyUI",
    bridgeUnavailable: "Open ComfyUI on the same origin and send the workflow again.",
    workflowFailed: "ComfyUI could not load this workflow.", failed: "Inspection failed. Try again.",
    invalid_image: "Could not read the image. Use a valid PNG, JPEG, or WebP.",
    file_too_large: "Each image must be 64 MiB or smaller.",
    invalid_upload: "The upload was incomplete.", popBlocked: "The browser blocked the new window.",
    refreshFailed: "Could not refresh the local index.", modelCount: "{total} indexed models",
    imageAlt: "Image being inspected", removeFile: "Close {name}", statusFor: "{name} · {status}"
  }
};

export let language = "zh-CN";
try {
  if (localStorage.getItem("metalens-language") === "en") language = "en";
} catch {
  // Browser storage can be disabled.
}

export function t(key, values = {}) {
  const template = messages[language][key] ?? key;
  return template.replace(/\{(\w+)\}/g, (match, name) => values[name] ?? match);
}

export function translatePage() {
  document.documentElement.lang = language;
  for (const node of document.querySelectorAll("[data-i18n]")) node.textContent = t(node.dataset.i18n);
  for (const node of document.querySelectorAll("[data-aria]")) node.setAttribute("aria-label", t(node.dataset.aria));
  const toggle = document.getElementById("language");
  toggle.textContent = language === "en" ? "EN / 中文" : "中 / EN";
  toggle.title = language === "en" ? "切换至简体中文" : "Switch to English";
  toggle.setAttribute("aria-label", toggle.title);
}

export function toggleLanguage() {
  language = language === "en" ? "zh-CN" : "en";
  try { localStorage.setItem("metalens-language", language); } catch {}
  translatePage();
}

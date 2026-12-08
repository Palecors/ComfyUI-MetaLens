# ComfyUI-MetaLens

[简体中文](README_ZH.md)

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB)
![Release 1.0.0](https://img.shields.io/badge/version-1.0.0-38bdf8)

MetaLens is a standalone offline image metadata and interactive workflow inspector served by ComfyUI at `/metalens`. Launch it directly from the ComfyUI top menu in its own browser tab, inspect PNG, JPEG, and WebP images in batches, verify local model availability, and load embedded workflows straight back onto your ComfyUI canvas.

The interface starts in Simplified Chinese. Click **中 / EN** in the toolbar to switch to English.

## Highlights

| Feature | What MetaLens inspects |
| --- | --- |
| **Standalone Workspace** | Open `/metalens` from the ComfyUI menu (`Shift + Click` for a new window). Batch drag-and-drop, file picker, and `Ctrl/⌘ + V` paste keep images in a session filmstrip with pan/zoom preview. |
| **Prompt & LoRA Extraction** | Extracts clean positive/negative prompts, `ConditioningZeroOut` state, LoRA Model/CLIP strengths (active & inactive), trigger words, and one-click `<lora:...>` copy strings while stripping UI cache bloat. |
| **Local Model Inventory** | Matches parsed checkpoints, diffusion models/UNETs, CLIP/text encoders, VAEs, upscalers, and LoRAs against your local ComfyUI `models/` directories (`Found locally` / `Missing locally`) with on-demand refresh. |
| **Multistage Pipeline** | Reconstructs ordered generation stages—initial resolution, samplers (built-in and third-party), upscalers, `FaceDetailer`, and `SeedVR2` passes—with steps, CFG, sampler, scheduler, denoise, and full-precision 64-bit seeds. |
| **Interactive Workflow Graph** | Pan, zoom, search nodes, and inspect node inputs/widgets for native workflows, or view topologically auto-laid-out graphs reconstructed from `prompt`-only images. Download `.workflow.json` or push native workflows back to ComfyUI via same-origin `BroadcastChannel`. |
| **Raw Metadata & Diagnostics** | Browse, search, and copy decoded `prompt`, `workflow`, `Comment`, `parameters`, Stealth PNGInfo, and EXIF/XMP/JPEG COM blocks, plus smart diagnostics when social apps re-encode images and strip metadata. |

## Supported Engines

| Engine | Metadata & Node Coverage |
| --- | --- |
| **ComfyUI** | Native `workflow` + API `prompt`, `prompt`-only graphs, and `workflow`-only fallback. Recognizes UNET/Checkpoint/GGUF (`UnetLoaderGGUF`, `CLIPLoaderGGUF`, `DualCLIPLoaderGGUF`), Triple/Quadruple CLIP, VAE, Upscaler, and SeedVR2 loaders; `LoraLoader`, `LoraManager` (active/inactive + Model/CLIP strengths + `TriggerWord Toggle`), `rgthree Power Lora`, and `WeiLinPromptUI` (`<wlr:...>` + bloated cache filtering); `CLIPTextEncode*`, `TextEncodeQwenImage*`, `TextEncodeMOSSImageEdit`, `CLIPTextEncodeLumina2` (excludes `system_prompt`), `CR Prompt Text` / `CR Text Concatenate`, `ComfySwitchNode`, `ImpactWildcardProcessor`, `Reroute`, `pipe` links, and third-party samplers. |
| **NovelAI V3 / V4 / V5** | `Comment` JSON, `v4_prompt` base & character captions with spatial coordinate radar plots, full sampler settings, and Alpha/RGB LSB **Stealth PNGInfo** (compressed and uncompressed, row- and column-major). |
| **AUTOMATIC1111 / Forge / WebUI** | `parameters` blocks from PNG chunks, JPEG EXIF `UserComment` / `JPEG_COM`, and WebP EXIF/XMP, including positive/negative prompts, model, sampler, scheduler, CFG, and seed. |
| **SwarmUI** | `sui_image_params` JSON metadata blocks (prompt, negative prompt, model, sampler, scheduler, steps, CFG, seed, and resolution). |

## Install

**ComfyUI Manager (Git URL)** — Open ComfyUI Manager, choose **Install via Git URL**, paste:

```text
https://github.com/qq761526920-dotcom/ComfyUI-MetaLens
```

**Manual Git Clone** — From your ComfyUI `custom_nodes` directory:

```sh
cd custom_nodes
git clone https://github.com/qq761526920-dotcom/ComfyUI-MetaLens.git
cd ComfyUI-MetaLens
python -m pip install -r requirements.txt
```

Run `pip` with the same Python interpreter ComfyUI uses (for ComfyUI Portable on Windows, use `python_embeded\python.exe`). `Pillow` is the only external Python package required; the HTTP endpoints reuse ComfyUI's built-in `aiohttp`.

## Use

1. Restart ComfyUI and click the **MetaLens** lens icon in the top toolbar, or open `/metalens` (also mounted at `/meta-lens`) on the same server.
2. Drag in, select, or paste (`Ctrl/⌘ + V`) PNG, JPEG, or WebP files (up to **64 MiB** per image). All parsing runs locally in memory without writing uploaded files to disk.
3. Switch between **Overview**, **Workflow**, and **Raw data**. When a native workflow is embedded, click **Send to ComfyUI** to load it into an open same-origin ComfyUI tab (save any unsaved canvas work beforehand).
4. Click **Refresh local index** after adding or moving model files to update local `found` / `missing` status badges.

| Shortcut | Action |
| --- | --- |
| `Ctrl+V` / `⌘+V` | Paste an image from the clipboard. |
| `Shift` + click the ComfyUI lens icon | Open MetaLens in a separate window or tab. |
| Mouse wheel / drag on image or graph | Zoom / pan. |
| Double-click the image | Reset preview zoom and position. |
| Arrow keys on the view tabs | Switch between Overview, Workflow, and Raw data. |

## Development

Run the Python unit test suite with ComfyUI's Python interpreter and verify JavaScript syntax with Node.js:

```sh
python -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)

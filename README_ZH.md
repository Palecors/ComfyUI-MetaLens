# ComfyUI-MetaLens

[English](README.md)

[![MIT 许可证](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB)
![版本 1.0.0](https://img.shields.io/badge/version-1.0.0-38bdf8)

MetaLens 是运行在 ComfyUI `/metalens` 路径上的**独立离线图像元数据与工作流检查器**。可直接从 ComfyUI 顶部工具栏一键新开标签页，支持批量拖入、粘贴原图，将复杂的生成信息整理为清晰可读的中文面板，并支持检查本地模型缺失情况、交互式查看节点工作流以及一键回传到 ComfyUI 画布。

界面默认使用简体中文，点击右上角 **中 / EN** 可随时切换为英文。

## 核心亮点

| 功能 | 说明 |
| --- | --- |
| **独立大屏检查页** | 从 ComfyUI 顶栏图标直接打开 `/metalens`（`Shift + 点击` 另开窗口）。支持批量拖拽、文件选择与 `Ctrl/⌘ + V` 剪贴板粘贴，顶部会话胶片条随时切换并对比多张原图，画布支持滚轮缩放与平移。 |
| **提示词与 LoRA 精炼提取** | 提取干净的正/负向提示词、识别 `ConditioningZeroOut` 归零状态、展开全部启用/禁用的 LoRA（Model/CLIP 双权重）与触发词，提供一键复制 `<lora:...>` 字符串，并自动剔除冗余 UI 缓存噪音。 |
| **本地模型库校验** | 按相对路径与文件基本名自动比对本地 ComfyUI `models/` 目录下的扩散模型、主模型、CLIP、VAE、放大模型与 LoRA，逐条标注「本地已找到 / 本地缺失」，支持随时一键刷新索引。 |
| **多阶段采样流水线** | 按拓扑执行顺序还原完整生成流程——初始分辨率、多轮采样（含内置与第三方采样器）、放大、`FaceDetailer` 与 `SeedVR2` 超分阶段，保留步数、CFG、采样器、调度器、降噪与高精度 64 位整数种子。 |
| **交互式工作流节点图** | 支持缩放、拖拽、搜索定位节点与点开输入/控件详情；包含原生 `workflow` 的图可完整还原布局并支持导出 `.workflow.json` 或一键「发送到 ComfyUI」；仅含 `prompt` 的图也会自动拓扑重建可读节点图。 |
| **原始数据浏览器与诊断** | 支持按数据块浏览、高亮搜索和复制解码后的 `prompt`、`workflow`、`Comment`、`parameters`、Stealth PNGInfo 隐写数据及 EXIF/XMP/JPEG COM；遇到被社交软件压缩剥离信息的图片会给出明确诊断提示。 |

## 支持的生成引擎

| 引擎 | 元数据与节点覆盖范围 |
| --- | --- |
| **ComfyUI** | 原生 `workflow` + API `prompt`、纯 `prompt` 重建图以及纯 `workflow` 兜底。覆盖 UNET/Checkpoint/GGUF（`UnetLoaderGGUF`、`CLIPLoaderGGUF`、`DualCLIPLoaderGGUF`）、Triple/Quadruple CLIP、VAE、Upscaler 与 SeedVR2 加载器；支持 `LoraLoader`、`LoraManager`（启用/禁用、Model/CLIP 双权重、`TriggerWord Toggle`）、`rgthree Power Lora` 及 `WeiLinPromptUI`（`<wlr:...>` 与大体积模板缓存过滤）；支持 `CLIPTextEncode*`、`TextEncodeQwenImage*`、`TextEncodeMOSSImageEdit`、`CLIPTextEncodeLumina2`（自动排除 `system_prompt`）、`CR Prompt Text` / `CR Text Concatenate`、`ComfySwitchNode`、`ImpactWildcardProcessor`、`Reroute`、`pipe` 链路及第三方采样器。 |
| **NovelAI V3 / V4 / V5** | `Comment` JSON、`v4_prompt` 基础画风词与多角色提示词 + 空间坐标雷达图、完整生成参数，以及 Alpha/RGB LSB **Stealth PNGInfo** 隐写解码（兼容压缩/未压缩、行优先/列优先）。 |
| **AUTOMATIC1111 / Forge / WebUI** | 兼容 PNG 文本块、JPEG EXIF `UserComment` / `JPEG_COM` 与 WebP EXIF/XMP 中的 `parameters` 块，完整提取正负向提示词、模型、采样器、调度器、CFG 与种子。 |
| **SwarmUI** | 支持解析 `sui_image_params` JSON 参数块（正负向提示词、模型、采样器、调度器、步数、CFG、种子与分辨率）。 |

## 安装

**通过 ComfyUI Manager 安装** — 打开 ComfyUI Manager，选择 **Install via Git URL（通过 Git URL 安装）**，填入：

```text
https://github.com/qq761526920-dotcom/ComfyUI-MetaLens
```

**手动 Git 克隆安装** — 在你的 ComfyUI `custom_nodes` 目录下运行：

```sh
cd custom_nodes
git clone https://github.com/qq761526920-dotcom/ComfyUI-MetaLens.git
cd ComfyUI-MetaLens
python -m pip install -r requirements.txt
```

请使用运行 ComfyUI 的同一份 Python 执行 `pip`（Windows 便携版请使用 `python_embeded\python.exe`）。本插件仅额外声明 `Pillow` 依赖，HTTP 服务直接复用 ComfyUI 自带的 `aiohttp`。

## 使用方法

1. 重启 ComfyUI 后，点击顶部工具栏中的 **MetaLens** 镜头图标，或在浏览器直接访问同一服务下的 `/metalens`（也可使用 `/meta-lens`）。
2. 上传、拖入或直接 `Ctrl/⌘ + V` 粘贴 PNG、JPEG、WebP 原图（单张上限 **64 MiB**）。所有图片均在服务端内存中实时解析，不会向磁盘写入上传文件。
3. 在右侧 **概览**、**工作流** 与 **原始数据** 之间切换。遇到包含原生工作流的原图时，点击 **发送到 ComfyUI** 即可通过同源通信直接加载到已打开的 ComfyUI 主画布（发送前如有未保存工作流请先手动保存）。
4. 新增或移动本地模型文件后，点击工具栏 **刷新本地索引** 即可立即更新匹配状态。

| 快捷操作 | 功能 |
| --- | --- |
| `Ctrl+V` / `⌘+V` | 直接粘贴剪贴板中的图片 |
| `Shift` + 点击 ComfyUI 顶栏图标 | 在新窗口或新标签页打开 MetaLens |
| 在预览图或工作流画布上滚轮 / 拖动 | 缩放 / 平移视图 |
| 双击预览图 | 重置图像缩放比例与位置 |
| 在标签栏上按左右方向键 | 切换「概览 / 工作流 / 原始数据」视图 |

## 开发与测试

使用 ComfyUI 的 Python 解释器运行全套单元测试（测试全部在内存中构造图像字节，不依赖本地图片夹具）：

```sh
python -m unittest discover -s tests -v
```

## 许可证

[MIT](LICENSE)

"""Extract and normalize generation metadata from PNG, JPEG, and WebP."""

from collections import Counter, deque
from itertools import islice
from io import BytesIO
import json
import math
import re
import struct
from xml.etree import ElementTree
import zlib

from PIL import ExifTags, Image

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
METADATA_LIMIT = 32 * 1024 * 1024
RAW_KEYS = ("prompt", "workflow", "Comment", "parameters", "stealth", "exif")
BLOAT_KEYS = {"temp_str", "token_list", "__lm_autocomplete_meta_text", "提示词模板"}


def _json_value(value):
    if isinstance(value, str):
        try:
            return json.loads(value, parse_float=_number, parse_constant=lambda _: None)
        except (ValueError, RecursionError):
            pass
    return value


def _dict(value):
    return value if isinstance(value, dict) else {}


def _items(value):
    return value if isinstance(value, list) else []


def _unbox(value):
    return value.get("__value__", value) if isinstance(value, dict) else value


def _string(value):
    value = _unbox(value)
    return value.strip() if isinstance(value, str) else ""


def _first_text(inputs, *keys):
    return next((text for key in keys if (text := _string(inputs.get(key)))), "")


def _inflate(data, window=zlib.MAX_WBITS):
    if len(data) > METADATA_LIMIT:
        return None
    inflater = zlib.decompressobj(window)
    try:
        value = inflater.decompress(data, METADATA_LIMIT + 1)
    except zlib.error:
        return None
    return value if inflater.eof and len(value) <= METADATA_LIMIT else None


def _decode(data, fallback="latin-1"):
    try:
        return data.decode("utf-8-sig").rstrip("\0")
    except UnicodeDecodeError:
        return data.decode(fallback, errors="replace").rstrip("\0")


def _exif_text(data):
    if isinstance(data, str):
        return data.rstrip("\0")
    if data.startswith(b"ASCII\0\0\0"):
        return _decode(data[8:])
    if data.startswith(b"UNICODE\0"):
        data = data[8:]
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return data.decode("utf-16", errors="replace").rstrip("\0")
        if len(data) % 2:
            data = data[:-1]
        encoding = "utf-16-le" if data[1::2].count(0) > data[::2].count(0) else "utf-16-be"
        candidates = [data.decode(key, errors="replace").rstrip("\0") for key in
                      (encoding, "utf-16-be" if encoding.endswith("le") else "utf-16-le")]
        return max(candidates, key=lambda text: bool(re.search(r"Steps:|prompt:|workflow:|^\s*[\[{]", text)))
    return _decode(data)


def _png_text(kind, data):
    key, sep, value = data.partition(b"\0")
    if not sep:
        return None
    if kind == b"zTXt":
        value = _inflate(value[1:]) if value[:1] == b"\0" else None
    elif kind == b"iTXt":
        if len(value) < 2 or value[1] != 0:
            return None
        fields = value[2:].split(b"\0", 2)
        if len(fields) != 3:
            return None
        value = _inflate(fields[2]) if value[0] == 1 else fields[2] if value[0] == 0 else None
    if value is not None:
        return key.decode("latin-1"), _decode(value)


def _png_chunks(raw):
    info = {"png_chunks": [], "trailing_bytes": 0}
    text, exif = {}, []
    offset = len(PNG_SIGNATURE)
    has_data = False
    while offset + 12 <= len(raw):
        length, kind = struct.unpack_from(">I4s", raw, offset)
        end = offset + 12 + length
        if end > len(raw):
            break
        if kind == b"IDAT":
            has_data = True
        else:
            data = memoryview(raw)[offset + 8:end - 4]
            info["png_chunks"].append(kind.decode("ascii", errors="replace"))
            if kind == b"IHDR" and offset == 8 and length == 13:
                width, height, bit_depth, color_type = struct.unpack_from(">IIBB", data)
                info.update(width=width, height=height, bit_depth=bit_depth, color_type=color_type)
            elif kind in (b"tEXt", b"zTXt", b"iTXt") and length <= METADATA_LIMIT:
                if entry := _png_text(kind, bytes(data)):
                    text[entry[0]] = entry[1]
            elif kind == b"eXIf" and length <= METADATA_LIMIT:
                exif.append(bytes(data))
            elif kind == b"IEND":
                info["trailing_bytes"] = len(raw) - end
                if info.get("width") and info.get("height") and has_data:
                    return info, text, exif
                break
        offset = end
    raise ValueError("Invalid PNG structure")


def _pack_bits(bits):
    packed = bytearray()
    byte = 0
    for index, bit in enumerate(bits, 1):
        byte = (byte << 1) | bit
        if index % 8 == 0:
            packed.append(byte)
            byte = 0
    return bytes(packed)


def _stealth_bits(image, channels, column_major):
    pixels = image.load()
    width, height = image.size
    coordinates = ((x, y) for x in range(width) for y in range(height)) if column_major else (
        (x, y) for y in range(height) for x in range(width)
    )
    for xy in coordinates:
        pixel = pixels[xy]
        for channel in channels:
            yield pixel[channel] & 1


def _stealth(raw, *, rgb=True):
    # Pillow inflates the raster on first access. Python checks only the
    # 152-bit header unless a valid signature is present.
    try:
        with Image.open(BytesIO(raw)) as image:
            if image.mode not in ("RGB", "RGBA") or image.width * image.height < 51:
                return None
            width, height = image.size
            carriers = [(b"stealth_rgb", (0, 1, 2))] if rgb else []
            if image.mode == "RGBA":
                carriers.insert(0, (b"stealth_png", (3,)))
            for prefix, channels in carriers:
                for column_major in (True, False):
                    bits = _stealth_bits(image, channels, column_major)
                    header = _pack_bits(islice(bits, 152))
                    if len(header) != 19 or header[:15] not in (prefix + b"comp", prefix + b"info"):
                        continue
                    length = int.from_bytes(header[15:], "big")
                    capacity = width * height * len(channels) - 152
                    if not length or length % 8 or length > min(capacity, METADATA_LIMIT * 8):
                        continue
                    payload = _pack_bits(islice(bits, length))
                    if header[:15].endswith(b"comp"):
                        payload = _inflate(payload, 16 + zlib.MAX_WBITS)
                    if payload:
                        return {"signature": header[:15].decode(), "order": "column" if column_major else "row",
                                "payload": _json_value(_decode(payload))}
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        pass
    return None


def _jpeg_segments(raw):
    offset = 2
    while offset + 4 <= len(raw) and raw[offset] == 0xFF:
        while offset < len(raw) and raw[offset] == 0xFF:
            offset += 1
        if offset + 2 >= len(raw):
            break
        marker = raw[offset]
        offset += 1
        if marker in (0xDA, 0xD9):
            break
        if marker == 1 or 0xD0 <= marker <= 0xD7:
            continue
        length = int.from_bytes(raw[offset:offset + 2], "big")
        if length < 2 or offset + length > len(raw):
            break
        yield marker, raw[offset + 2:offset + length]
        offset += length


def _webp_chunks(raw):
    end = min(len(raw), 8 + int.from_bytes(raw[4:8], "little"))
    offset = 12
    while offset + 8 <= end:
        kind, length = struct.unpack_from("<4sI", raw, offset)
        offset += 8
        if offset + length > end:
            break
        if kind not in (b"VP8 ", b"VP8L", b"ANMF", b"ALPH") and length <= METADATA_LIMIT:
            yield kind, raw[offset:offset + length]
        offset += length + length % 2


def _exif_fields(exif):
    fields = dict(exif)
    if 34665 in fields:
        fields.update(exif.get_ifd(34665))
    return {
        ExifTags.TAGS.get(tag, str(tag)): _exif_text(value)
        for tag, value in fields.items() if isinstance(value, (bytes, str))
    }


def _embedded_text(text, value):
    """Accept ComfyUI's key:JSON EXIF values and generation comment blocks."""
    if not isinstance(value, str) or not value:
        return
    match = re.match(r"^\s*(prompt|workflow|Comment|parameters|Description|Software|Source)\s*:(.*)", value, re.S)
    if match:
        text.setdefault(match[1], match[2].strip())
        return
    parsed = _json_value(value)
    if isinstance(parsed, dict):
        if any(key in parsed for key in ("workflow", "parameters")) or isinstance(parsed.get("prompt"), dict):
            for key in (*RAW_KEYS[:4], "Source", "Software", "Description"):
                if key in parsed:
                    text.setdefault(key, parsed[key])
        elif any(key in parsed for key in ("v4_prompt", "v4_negative_prompt", "uc", "steps")):
            text.setdefault("Comment", parsed)
    elif re.search(r"(?m)^\s*Steps:\s*\d+", value):
        text.setdefault("parameters", value)


def _xmp_text(data, text):
    # XMP metadata has no need for custom entities or document types.
    if b"<!DOCTYPE" in data.upper():
        return
    try:
        root = ElementTree.fromstring(data)
    except (ElementTree.ParseError, ValueError):
        return
    keys = {key.lower(): key for key in (*RAW_KEYS[:4], "Description", "Software", "Source")}
    for node in root.iter():
        fields = list(node.attrib.items())
        if node.text and node.text.strip():
            fields.append((node.tag, node.text.strip()))
        for name, value in fields:
            key = keys.get(name.rsplit("}", 1)[-1].lower())
            if key:
                text.setdefault(key, value)
            _embedded_text(text, value)


def _read_metadata(raw):
    png = raw.startswith(PNG_SIGNATURE)
    exif_blocks = []
    plain_jfif = False
    if png:
        info, text, exif_blocks = _png_chunks(raw)
        info["format"] = "PNG"
        stealth = _stealth(raw) if info["color_type"] in (2, 6) else None
    else:
        text, stealth = {}, None
        try:
            with Image.open(BytesIO(raw)) as image:
                if image.format not in ("JPEG", "WEBP"):
                    raise ValueError("Unsupported image format")
                info = {"format": image.format, "width": image.width, "height": image.height}
                if image.format == "WEBP" and image.mode == "RGBA":
                    stealth = _stealth(raw, rgb=False)
                if image.info.get("exif"):
                    exif_blocks.append(image.info["exif"])
        except (OSError, SyntaxError, Image.DecompressionBombError) as error:
            raise ValueError("Invalid image") from error

    exif = {}
    if info["format"] == "JPEG":
        plain_jfif = True
        has_jfif = False
        for marker, data in _jpeg_segments(raw):
            if marker == 0xE0 and data.startswith(b"JFIF\0"):
                has_jfif = True
            elif marker == 0xFE:
                exif.setdefault("JPEG_COM", []).append(_decode(data))
                _embedded_text(text, _decode(data))
                plain_jfif = False
            elif marker == 0xE1:
                if data.startswith(b"Exif\0\0"):
                    exif_blocks.append(data)
                elif data.startswith(b"http://ns.adobe.com/xap/1.0/\0"):
                    _xmp_text(data.split(b"\0", 1)[1], text)
                plain_jfif = False
            elif 0xE0 <= marker <= 0xEF:
                plain_jfif = False
        plain_jfif = plain_jfif and has_jfif
    elif info["format"] == "WEBP":
        for kind, data in _webp_chunks(raw):
            if kind == b"EXIF":
                exif_blocks.append(data)
            elif kind == b"XMP ":
                exif["XMP"] = _decode(data)
                _xmp_text(data, text)
                _embedded_text(text, exif["XMP"])
            elif kind.upper() in (b"PROM", b"PRMT", b"WORK", b"WKFL"):
                key = "prompt" if kind.upper() in (b"PROM", b"PRMT") else "workflow"
                text.setdefault(key, _decode(data))

    for data in dict.fromkeys(exif_blocks):
        if len(data) > METADATA_LIMIT:
            continue
        try:
            tags = Image.Exif()
            tags.load(data)
            exif.update(_exif_fields(tags))
        except (OSError, ValueError, SyntaxError, IndexError, struct.error):
            continue
    for key, value in exif.items():
        _embedded_text(text, value)
        if key in ("ImageDescription", "Software") and isinstance(value, str):
            text.setdefault("Description" if key == "ImageDescription" else key, value)
    return info, text, stealth, exif, plain_jfif


MODEL_LOADERS = {
    "UNETLoader": ("unet", ("unet_name", "model_name", "model")),
    "UnetLoaderGGUF": ("unet", ("unet_name", "model_name", "model")),
    "UnetLoaderGGUFAdvanced": ("unet", ("unet_name", "model_name", "model")),
    "LoadDiffusionModel": ("unet", ("unet_name", "model_name", "model")),
    "DiffusionModelLoader": ("unet", ("unet_name", "model_name", "model")),
    "DiffusionModelLoaderKJ": ("unet", ("model_name", "unet_name", "model")),
    "NunchakuFluxDiTLoader": ("unet", ("model_path", "model_name", "model")),
    "CheckpointLoader": ("checkpoint", ("ckpt_name", "checkpoint_name")),
    "CheckpointLoaderSimple": ("checkpoint", ("ckpt_name", "checkpoint_name")),
    "CheckpointLoaderNF4": ("checkpoint", ("ckpt_name",)),
    "CheckpointLoader|pysssss": ("checkpoint", ("ckpt_name",)),
    "Efficient Loader": ("checkpoint", ("ckpt_name",)),
    "CLIPLoader": ("clip", ("clip_name",)),
    "CLIPLoaderGGUF": ("clip", ("clip_name",)),
    "DualCLIPLoader": ("clip", ("clip_name1", "clip_name2")),
    "DualCLIPLoaderGGUF": ("clip", ("clip_name1", "clip_name2")),
    "TripleCLIPLoader": ("clip", ("clip_name1", "clip_name2", "clip_name3")),
    "QuadrupleCLIPLoader": ("clip", ("clip_name1", "clip_name2", "clip_name3", "clip_name4")),
    "VAELoader": ("vae", ("vae_name", "model_name", "model")),
    "UpscaleModelLoader": ("upscaler", ("model_name", "upscale_model")),
    "SeedVR2LoadDiTModel": ("unet", ("model", "model_name", "dit_model")),
    "SeedVR2LoadVAEModel": ("vae", ("model", "model_name", "vae_model")),
}
MULTI_KEY_LOADERS = {"DualCLIPLoader", "DualCLIPLoaderGGUF", "TripleCLIPLoader", "QuadrupleCLIPLoader"}
MANAGER_LOADERS = {"Lora Loader (LoraManager)", "Lora Stacker (LoraManager)"}
TRIGGER = "TriggerWord Toggle"
LORA_PATTERN = re.compile(r"<lora:([^:>]+):([^:>]+)(?::([^>]+))?>", re.I)
WLR_PATTERN = re.compile(r"<wlr:([^:>]+):([^:>]+)(?::([^:>]+))?(?::([^>]+))?>", re.I)
SAMPLERS = {"KSampler", "KSamplerAdvanced", "SamplerCustomAdvanced", "SamplerCustom"}
INIT = {"EmptyLatentImage", "EmptySD3LatentImage", "EmptyFlux2LatentImage", "ResolutionPreset"}
UPSCALES = {"LatentUpscaleBy", "LatentUpscale", "ImageScaleBy", "ImageScale", "ImageUpscaleWithModel"}
SEEDVR = {"SeedVR2Preprocess", "SeedVR2Conditioning", "SeedVR2PostProcessing", "SeedVR2VideoUpscaler", "SeedVR2"}
STAGES = dict.fromkeys(INIT, "resolution") | dict.fromkeys(SAMPLERS, "sampler") | dict.fromkeys(
    UPSCALES, "upscale"
) | {"FaceDetailer": "detailer"} | dict.fromkeys(SEEDVR, "seedvr2")
DATA_PORTS = ("latent_image", "latent", "samples", "image", "images", "pixels", "input_image",
              "video", "frames", "input", "conditioning", "resolution", "width", "height")
PROMPT_PORTS = {"conditioning", "conditioning_1", "conditioning_2", "conditioning_to",
                "conditioning_from", "cond", "cond1", "cond2", "basic_pipe", "pipe",
                "detailer_pipe", "context", "context_big", "bus", "string", "strings",
                "positive", "negative", "delimiter", "text_g", "text_l", "clip_g",
                "clip_l", "t5xxl", "bert", "mt5xl"}
POSITIVE_ONLY_KEYS = {"positive", "positive_prompt", "text_positive"}
NEGATIVE_ONLY_KEYS = {"negative", "negative_prompt", "text_negative"}
PROMPT_TEXT_KEYS = (
    "user_prompt", "populated_text", "prompt", "text", "value",
    "opt_text", "prefix_prompt", "用户提示词", "wildcard_text", "input_text",
)
NON_PROMPT_PORTS = {
    "model", "clip", "vae", "image", "images", "pixels", "mask", "latent", "latent_image",
    "samples", "sigmas", "noise", "sampler", "sampler_name", "scheduler", "seed", "noise_seed",
    "steps", "cfg", "denoise", "width", "height", "latent_width", "latent_height", "mode",
    "ref_image_size", "edit_format", "system_prompt", "filename_prefix", "lora_name",
    "unet_name", "ckpt_name", "vae_name", "clip_name", "control_net", "upscale_model",
}
PASS_THROUGH_WORDS = ("reroute", "showtext", "display", "bypass", "everywhere", "getnode", "setnode")
ENCODER_FALLBACK_WORDS = ("textencode", "cliptextencode", "weilinprompt", "prompt text", "promptselector", "wildcard")


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        if isinstance(value, int) or (isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip())):
            return int(value)
        number = float(value)
        return number if math.isfinite(number) else None
    except (ValueError, OverflowError):
        return None


def _enabled(value):
    return value.strip().lower() not in ("", "false", "off", "0") if isinstance(value, str) else bool(value)


def _trigger_words(inputs):
    entries = _items(_json_value(_unbox(inputs.get("toggle_trigger_words"))))
    words = []
    pending = list(reversed(entries))
    while pending:
        entry = _dict(pending.pop())
        if not _enabled(entry.get("active", bool(entry.get("items")))):
            continue
        pending.extend(reversed(_items(entry.get("items"))))
        if word := _first_text(entry, "text", "word", "trigger_word"):
            words.append(word)
    return list(dict.fromkeys(words))


def _lora_stem(name):
    return name.replace("\\", "/").rsplit("/", 1)[-1].casefold().removesuffix(".safetensors")


def _lora_entries(kind, inputs):
    if kind in ("LoraLoader", "LoraLoaderModelOnly"):
        model = _number(inputs.get("strength_model"))
        clip = model if kind == "LoraLoaderModelOnly" else _number(inputs.get("strength_clip"))
        return [(_string(inputs.get("lora_name")), model, clip, True)]
    if kind == "Power Lora Loader (rgthree)":
        entries = []
        for key, value in inputs.items():
            if re.fullmatch(r"lora_\d+", key) and isinstance(value, dict):
                strength = _number(value.get("strength"))
                clip = _number(value.get("strengthTwo"))
                entries.append((_string(value.get("lora")), strength, strength if clip is None else clip,
                                _enabled(value.get("on", True))))
        return entries
    if kind.startswith("WeiLinPromptUI"):
        entries = []
        seen_names = set()
        for key in ("positive", "text", "prompt", "opt_text"):
            for name, model, clip, active in WLR_PATTERN.findall(_string(inputs.get(key))):
                stem = _lora_stem(name)
                if stem in seen_names:
                    continue
                seen_names.add(stem)
                entries.append((name.strip(), _number(model), _number(clip or model),
                                _enabled(active) if active is not None else True))
        return entries
    if kind not in MANAGER_LOADERS:
        return []
    text_entries = {
        _lora_stem(name.strip()): (name.strip(), _number(model), _number(clip or model))
        for name, model, clip in LORA_PATTERN.findall(_string(inputs.get("text")))
    }
    entries = []
    for value in _items(_json_value(_unbox(inputs.get("loras")))):
        value = _dict(value)
        name = _first_text(value, "name", "lora_name")
        fallback = text_entries.pop(_lora_stem(name), (name, None, None))
        model = _number(value.get("strength"))
        clip = _number(value.get("clipStrength"))
        entries.append((name, fallback[1] if model is None else model, fallback[2] if clip is None else clip,
                        _enabled(value.get("active", True))))
    entries.extend((*entry, True) for entry in text_entries.values())
    return entries


def _strength_text(value):
    return str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)


def _lora_syntax(loras):
    syntax = []
    for item in loras:
        if not item["active"]:
            continue
        name = item["name"].replace("\\", "/").rsplit("/", 1)[-1]
        if name.lower().endswith(".safetensors"):
            name = name[:-len(".safetensors")]
        model, clip = item["strength_model"], item["strength_clip"]
        strengths = _strength_text(model)
        if clip != model:
            strengths += ":" + _strength_text(clip)
        syntax.append(f"<lora:{name}:{strengths}>")
    return " ".join(syntax)


def _link(value, nodes):
    return (
        isinstance(value, list) and len(value) == 2 and type(value[0]) in (str, int)
        and type(value[1]) is int and str(value[0]) in nodes
    )


def _topology(nodes):
    outgoing = {key: [] for key in nodes}
    incoming = dict.fromkeys(nodes, 0)
    layers = dict.fromkeys(nodes, 0)
    links = []
    for target, node in nodes.items():
        for slot, (name, value) in enumerate(_dict(node.get("inputs")).items()):
            if _link(value, nodes):
                source = str(value[0])
                outgoing[source].append(target)
                incoming[target] += 1
                links.append({"id": len(links) + 1, "source": source, "source_slot": value[1],
                              "target": target, "target_slot": slot, "type": name})
    ready = deque(key for key, count in incoming.items() if count == 0)
    order = []
    while ready:
        source = ready.popleft()
        order.append(source)
        for target in outgoing[source]:
            layers[target] = max(layers[target], layers[source] + 1)
            incoming[target] -= 1
            if incoming[target] == 0:
                ready.append(target)
    # Cyclic leftovers still appear in the inspector.
    order.extend(key for key, count in incoming.items() if count)
    return order, layers, links


def _sanitize(value, *, preview=False, depth=0):
    if depth > 64:
        return None
    if isinstance(value, dict):
        return {key: _sanitize(item, preview=preview or key == "widgets_values", depth=depth + 1)
                for key, item in value.items() if key not in BLOAT_KEYS}
    if isinstance(value, list):
        entries = value[:100] if preview else value
        return [_sanitize(item, preview=preview, depth=depth + 1) for item in entries]
    if isinstance(value, str) and preview:
        if len(value) > 2048 and value.lstrip().startswith(("{", "[")):
            return "…"
        return value[:4096] + ("…" if len(value) > 4096 else "")
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _category(kind):
    lower = kind.lower()
    if "lora" in lower and not lower.startswith("weilinprompt"):
        return "lora"
    if kind in MODEL_LOADERS or "loader" in lower:
        return "loader"
    if kind in SAMPLERS or kind == "FaceDetailer" or "scheduler" in lower:
        return "sampler"
    if kind in UPSCALES or kind in SEEDVR or "upscale" in lower:
        return "upscale"
    if re.match(r"^(save|preview)", lower):
        return "output"
    if any(part in lower for part in ("prompt", "textencode", "string", "conditioning", "triggerword")):
        return "prompt"
    return "other"


def _pair(value, default):
    if isinstance(value, dict):
        value = [value.get("0", value.get("x")), value.get("1", value.get("y"))]
    if not isinstance(value, list) or len(value) < 2:
        return list(default)
    values = [_number(part) for part in value[:2]]
    return [number if number is not None and abs(number) <= 1e7 else fallback
            for number, fallback in zip(values, default)]


def _native_link(link):
    if isinstance(link, list) and len(link) >= 5:
        link = dict(zip(("id", "origin_id", "origin_slot", "target_id", "target_slot", "type"), link))
    link = _dict(link)
    if not all(type(link.get(key)) in (int, str) for key in ("origin_id", "target_id")):
        return None
    return {"id": link.get("id"), "source": str(link["origin_id"]), "source_slot": link.get("origin_slot"),
            "target": str(link["target_id"]), "target_slot": link.get("target_slot"), "type": link.get("type")}


def _graph(workflow, nodes, order, layers, links):
    visible = []
    if workflow:
        for value in workflow["nodes"]:
            item = _dict(value)
            if type(item.get("id")) not in (int, str):
                continue
            node_id = str(item["id"])
            kind = _string(item.get("type")) or "Unknown"
            values = {
                port["name"]: f"#{port['link']}" if port.get("link") is not None else port.get("type")
                for port in _items(item.get("inputs")) if isinstance(port, dict) and isinstance(port.get("name"), str)
            }
            values.update(_dict(nodes.get(node_id, {}).get("inputs")))
            visible.append({
                "id": node_id, "type": kind, "title": _string(item.get("title")) or kind,
                "pos": _pair(item.get("pos"), (0, 0)), "size": _pair(item.get("size"), (220, 94)),
                "category": _category(kind), "inputs_summary": _sanitize(values, preview=True),
                "widgets_values": _sanitize(item.get("widgets_values", []), preview=True),
            })
        return {"source": "workflow", "nodes": visible,
                "links": [value for item in workflow["links"] if (value := _native_link(item))],
                "groups": _sanitize(_items(workflow.get("groups")), preview=True)}
    rows = Counter()
    for node_id in order:
        node = nodes[node_id]
        kind = node["class_type"]
        layer = layers[node_id]
        visible.append({
            "id": node_id, "type": kind, "title": _string(_dict(node.get("_meta")).get("title")) or kind,
            "pos": [layer * 288 + 24, rows[layer] * 132 + 24], "size": [224, 94],
            "category": _category(kind), "inputs_summary": _sanitize(_dict(node.get("inputs")), preview=True),
            "widgets_values": [],
        })
        rows[layer] += 1
    return {"source": "prompt_auto", "nodes": visible, "links": links, "groups": []} if visible else None


def _natural_key(key):
    match = re.search(r"(\d+)$", key)
    return (re.sub(r"\d+$", "", key), int(match[1]) if match else -1, key)


def _has_value(inputs, key, nodes):
    return bool(_string(inputs.get(key)) or _link(inputs.get(key), nodes))


def _is_sampler_node(kind, inputs):
    lower = kind.lower()
    if kind in SAMPLERS:
        return True
    if "sampler" in lower and not lower.endswith("select") and "preset" not in lower:
        return any(k in inputs for k in ("positive", "guider", "conditioning", "basic_pipe", "pipe", "context"))
    if kind in ("FaceDetailer", "DetailerForEach", "UltimateSDUpscale"):
        return any(k in inputs for k in ("positive", "basic_pipe", "pipe"))
    return False


def _trace_prompt(nodes, origin, polarity):
    visited = set()
    zeroed = False
    stack = [(origin, None)]
    results = []
    excluded = NEGATIVE_ONLY_KEYS if polarity == "positive" else POSITIVE_ONLY_KEYS
    while stack:
        value, operation = stack.pop()
        if operation is not None:
            count, delimiter = operation
            segments = results[-count:]
            del results[-count:]
            results.append(delimiter.join(dict.fromkeys(segment for segment in segments if segment)))
            continue
        if not _link(value, nodes):
            value = _unbox(value)
            results.append(value if isinstance(value, str) else "")
            continue
        node_id = str(value[0])
        if node_id in visited:
            results.append("")
            continue
        visited.add(node_id)
        node = nodes[node_id]
        kind, inputs = node["class_type"], _dict(node.get("inputs"))
        if kind == "ConditioningZeroOut":
            zeroed = True
        if kind.startswith(TRIGGER):
            results.append(", ".join(_trigger_words(inputs)) or _first_text(inputs, "text", "value"))
            continue
        delimiter = ", "
        selected = []
        lower_kind = kind.lower()
        if kind.startswith("WeiLinPromptUI"):
            weilin_keys = (
                ("negative", "negative_prompt", "text_negative") if polarity == "negative"
                else ("positive", "positive_prompt", "text_positive", "prompt", "text", "value", "opt_text")
            )
            chosen = next((inputs[key] for key in weilin_keys if _has_value(inputs, key, nodes)), None)
            selected = [chosen] if chosen is not None else []
        elif "on_true" in inputs or "on_false" in inputs:
            primary = "on_true" if _enabled(inputs.get("switch", True)) else "on_false"
            secondary = "on_false" if primary == "on_true" else "on_true"
            chosen = inputs[primary] if _has_value(inputs, primary, nodes) else inputs.get(secondary)
            if chosen is not None:
                selected = [chosen]
        elif "switch" in lower_kind and "select" in inputs and any(
            k.startswith(("input", "any")) for k in inputs
        ):
            sel_num = _number(inputs.get("select"))
            if sel_num is not None:
                for prefix in ("input", "input_", "any", "any_"):
                    cand = f"{prefix}{sel_num}"
                    if cand in inputs and _has_value(inputs, cand, nodes):
                        selected = [inputs[cand]]
                        break
            if not selected:
                selected = [v for k, v in sorted(inputs.items(), key=lambda kv: _natural_key(kv[0]))
                            if k.startswith(("input", "any")) and _link(v, nodes)]
        elif ("Concatenate" in kind or kind in ("JoinStrings", "StringJoin", "JoinStringMulti", "StringAppend", "TextAppend")
              or "concat" in lower_kind):
            selected = [item for key, item in sorted(inputs.items(), key=lambda kv: _natural_key(kv[0]))
                        if key not in ("delimiter", "separator", "sep") and not isinstance(item, bool)
                        and (key.startswith(("string", "text", "part")) or key in ("a", "b", "prefix", "suffix"))]
            raw_delim = inputs.get("delimiter", inputs.get("separator", inputs.get("sep", "")))
            delimiter = raw_delim if isinstance(raw_delim, str) else ""
        elif polarity == "negative" and any(_has_value(inputs, k, nodes) for k in NEGATIVE_ONLY_KEYS):
            selected = [inputs[k] for k in NEGATIVE_ONLY_KEYS if _has_value(inputs, k, nodes)]
        elif _has_value(inputs, "user_prompt", nodes):
            selected = [inputs["user_prompt"]]
        elif _has_value(inputs, "populated_text", nodes):
            selected = [inputs["populated_text"]]
        else:
            seen_keys = set()
            for key in PROMPT_TEXT_KEYS:
                if key in inputs and key not in excluded and key not in seen_keys and _has_value(inputs, key, nodes):
                    selected.append(inputs[key])
                    seen_keys.add(key)
            for key, item in inputs.items():
                if key in excluded or key in seen_keys or key in NON_PROMPT_PORTS or key in ("delimiter", "separator", "sep"):
                    continue
                if key in PROMPT_PORTS or re.fullmatch(r"(?:text|string)(?:_?[a-z0-9]+)", key):
                    if _has_value(inputs, key, nodes):
                        selected.append(item)
                        seen_keys.add(key)
        if not selected:
            if any(w in lower_kind for w in PASS_THROUGH_WORDS) or any(
                k in ("", "input", "any", "anything", "in", "source") and _link(inputs.get(k), nodes)
                for k in inputs
            ):
                for key in ("", "input", "any", "anything", "in", "source", "text", "value", "prompt"):
                    if key in inputs and _link(inputs[key], nodes):
                        selected = [inputs[key]]
                        break
            if not selected:
                candidates = [v for k, v in inputs.items()
                              if k not in NON_PROMPT_PORTS and k not in excluded
                              and (_link(v, nodes) or (isinstance(_unbox(v), str) and _unbox(v).strip()))]
                if len(candidates) == 1:
                    selected = candidates
        if selected:
            stack.append((None, (len(selected), delimiter)))
            stack.extend((item, None) for item in reversed(selected))
        else:
            results.append("")
    return results[0].strip(), zeroed


def _reference(nodes, value):
    return _dict(nodes[str(value[0])].get("inputs")) if _link(value, nodes) else {}


def _sampler_prompts(nodes, primary_order, all_order):
    seen = list(primary_order) + [nid for nid in all_order if nid not in set(primary_order)]
    best_pos, best_neg, best_zeroed = "", "", False

    for node_id in seen:
        node = nodes[node_id]
        kind, inputs = node["class_type"], _dict(node.get("inputs"))
        if not _is_sampler_node(kind, inputs):
            continue
        if "guider" in inputs:
            guider_inputs = _reference(nodes, inputs["guider"])
            if guider_inputs:
                inputs = guider_inputs
        positive = inputs.get("positive", inputs.get("conditioning", inputs.get("cond1")))
        negative = inputs.get("negative", inputs.get("cond2") if "cond1" in inputs and "negative" not in inputs else None)
        pos, neg, zeroed = "", "", False
        if positive is not None or negative is not None:
            if positive is not None:
                pos, _ = _trace_prompt(nodes, positive, "positive")
            if negative is not None:
                neg, zeroed = _trace_prompt(nodes, negative, "negative")
        if not pos or (not neg and not zeroed):
            for pipe_key in ("basic_pipe", "pipe", "detailer_pipe", "context", "context_big"):
                if _link(inputs.get(pipe_key), nodes):
                    if not pos:
                        pos, _ = _trace_prompt(nodes, inputs[pipe_key], "positive")
                    if not neg and not zeroed:
                        neg, z = _trace_prompt(nodes, inputs[pipe_key], "negative")
                        zeroed = zeroed or z
        if pos and not best_pos:
            best_pos = pos
        if neg and not best_neg:
            best_neg = neg
        best_zeroed = best_zeroed or zeroed
        if best_pos and (best_neg or best_zeroed or negative is None):
            return best_pos, best_neg, best_zeroed

    if not best_pos or (not best_neg and not best_zeroed):
        neg_targets = set()
        for node_id, node in nodes.items():
            kind, inputs = node["class_type"], _dict(node.get("inputs"))
            if kind == "ConditioningZeroOut":
                best_zeroed = True
                if _link(inputs.get("conditioning"), nodes):
                    neg_targets.add(str(inputs["conditioning"][0]))
            for nk in NEGATIVE_ONLY_KEYS:
                if _link(inputs.get(nk), nodes):
                    neg_targets.add(str(inputs[nk][0]))
            if "guider" in inputs:
                gi = _reference(nodes, inputs["guider"])
                for nk in NEGATIVE_ONLY_KEYS:
                    if _link(gi.get(nk), nodes):
                        neg_targets.add(str(gi[nk][0]))
        for node_id in seen:
            node = nodes[node_id]
            kind, inputs = node["class_type"], _dict(node.get("inputs"))
            lower_kind = kind.lower()
            if kind == "ConditioningZeroOut" or not any(w in lower_kind for w in ENCODER_FALLBACK_WORDS):
                continue
            if not best_pos and node_id not in neg_targets:
                if any(k in inputs for k in ("prompt", "user_prompt", "text", "positive", "positive_prompt",
                                             "populated_text", "value", "opt_text", "prefix_prompt", "text_g", "text_l", "t5xxl")):
                    cand_pos, _ = _trace_prompt(nodes, [node_id, 0], "positive")
                    if cand_pos:
                        best_pos = cand_pos
            if not best_neg and (node_id in neg_targets or any(_has_value(inputs, nk, nodes) for nk in NEGATIVE_ONLY_KEYS)):
                cand_neg, z = _trace_prompt(nodes, [node_id, 0], "negative")
                if cand_neg:
                    best_neg = cand_neg
                best_zeroed = best_zeroed or z
            if best_pos and (best_neg or best_zeroed):
                break
    return best_pos, best_neg, best_zeroed


def _clean_widget_text(items):
    skip_words = {"fixed", "randomize", "increment", "decrement", "auto", "enable", "disable",
                  "true", "false", "euler", "simple", "normal", "karras", "自动", "固定", "填充", "裁剪"}
    texts = []
    for item in _items(items):
        if not isinstance(item, str):
            continue
        s = item.strip()
        if len(s) < 3 or s.lower() in skip_words:
            continue
        if len(s) > 2048 and s.lstrip().startswith(("{", "[")):
            continue
        if re.search(r"\.(?:safetensors|ckpt|pt|pth|bin|gguf|onnx|yaml)$", s, re.I):
            continue
        texts.append(s)
    return "\n".join(dict.fromkeys(texts))


def _workflow_prompts(workflow):
    all_nodes = [_dict(v) for v in _items(workflow.get("nodes")) if type(_dict(v).get("id")) in (int, str)]
    active_nodes = [n for n in all_nodes if n.get("mode", 0) not in (2, 4)] or all_nodes
    by_id = {str(n["id"]): n for n in active_nodes}
    link_map = {}
    for link in _items(workflow.get("links")):
        nl = _native_link(link)
        if nl and nl.get("id") is not None:
            link_map[nl["id"]] = nl

    def trace_wf(start_id, visited):
        if start_id in visited or start_id not in by_id:
            return ""
        visited.add(start_id)
        node = by_id[start_id]
        kind = _string(node.get("type"))
        lower = kind.lower()
        if any(w in lower for w in ("textencode", "weilinprompt", "prompt text", "primitivestring", "promptselector", "wildcard")):
            if txt := _clean_widget_text(node.get("widgets_values")):
                return txt
        parts = []
        for inp in _items(node.get("inputs")):
            if isinstance(inp, dict) and inp.get("link") in link_map:
                src = link_map[inp["link"]]["source"]
                if res := trace_wf(src, visited):
                    parts.append(res)
        if parts:
            return ", ".join(dict.fromkeys(parts))
        return _clean_widget_text(node.get("widgets_values"))

    pos, neg = "", ""
    for n in active_nodes:
        kind = _string(n.get("type"))
        lower = kind.lower()
        if "sampler" in lower or "guider" in lower:
            for inp in _items(n.get("inputs")):
                if not isinstance(inp, dict) or inp.get("link") not in link_map:
                    continue
                name = _string(inp.get("name")).lower()
                src = link_map[inp["link"]]["source"]
                if not pos and name in ("positive", "conditioning", "cond1"):
                    pos = trace_wf(src, set())
                elif not neg and name in ("negative", "cond2"):
                    neg = trace_wf(src, set())
    if not pos:
        for n in active_nodes:
            kind = _string(n.get("type"))
            lower = kind.lower()
            if any(w in lower for w in ("textencode", "weilinprompt", "prompt text", "primitivestring")):
                if cand := _clean_widget_text(n.get("widgets_values")):
                    pos = cand
                    break
    return pos, neg


def _resolution(inputs, previous, nodes, sizes, kind):
    width, height = previous
    if match := re.search(r"(\d{2,6})\s*[x×*]\s*(\d{2,6})",
                          _first_text(inputs, "resolution", "preset", "dimensions", "size")):
        width, height = map(int, match.groups())
    for axis, current in (("width", width), ("height", height)):
        value = inputs.get(axis)
        dim = _number(value)
        if dim is None and _link(value, nodes):
            dim = sizes.get(str(value[0]), (None, None))[0 if axis == "width" else 1]
        if dim is not None and 0 < dim <= 1e7:
            if axis == "width":
                width = int(dim)
            else:
                height = int(dim)
    scale = _number(inputs.get("scale_by"))
    if width and height and scale is not None and 0 < scale <= 1e4:
        return round(width * scale), round(height * scale)
    if kind in SEEDVR:
        short_edge = _number(inputs.get("resolution"))
        if width and height and short_edge is not None and 0 < short_edge <= 1e7:
            return round(width * short_edge / min(width, height)), round(height * short_edge / min(width, height))
    return width, height


def _pipeline(nodes, order):
    sizes, stages = {}, []
    for node_id in order:
        node = nodes[node_id]
        kind, inputs = node["class_type"], _dict(node.get("inputs"))
        previous = (None, None)
        for key in DATA_PORTS:
            value = inputs.get(key)
            if _link(value, nodes) and str(value[0]) in sizes:
                previous = sizes[str(value[0])]
                break
        width, height = sizes[node_id] = _resolution(inputs, previous, nodes, sizes, kind)
        stage_type = STAGES.get(kind) or ("sampler" if _is_sampler_node(kind, inputs) else None)
        if not stage_type:
            continue
        stage = {"node_id": node_id, "class_type": kind, "type": stage_type}
        if width and height:
            stage.update(width=width, height=height)
        values = dict(inputs)
        if kind == "SamplerCustomAdvanced":
            for key in ("noise", "guider", "sampler", "sigmas"):
                values.update(_reference(nodes, inputs.get(key)))
        for key in ("steps", "cfg", "seed", "denoise", "scale_by", "sampler_name", "scheduler",
                    "upscale_method", "start_at_step", "end_at_step"):
            value = values.get(key, values.get("noise_seed") if key == "seed" else None)
            if isinstance(value, str) or type(value) in (int, float):
                stage["sampler" if key == "sampler_name" else key] = (
                    str(value) if key == "seed" and isinstance(value, int) and abs(value) >= 2**53 else value
                )
        stages.append(stage)
    return stages


def _comfy(result, nodes, workflow):
    order, layers, links = _topology(nodes)
    result["engine"] = "comfyui"
    result["engine_label"] = "ComfyUI"
    result["graph"] = _graph(workflow, nodes, order, layers, links)
    result["pipeline"] = _pipeline(nodes, order)
    primary_order = order
    outputs = [key for key in order if _category(nodes[key]["class_type"]) == "output"]
    if outputs:
        upstream = set()
        parents = {}
        for link in links:
            parents.setdefault(link["target"], []).append(link["source"])
        while outputs:
            key = outputs.pop()
            if key not in upstream:
                upstream.add(key)
                outputs.extend(parents.get(key, ()))
        primary_order = [key for key in order if key in upstream]
    positive, negative, zeroed = _sampler_prompts(nodes, primary_order, order)
    if not positive and not nodes and workflow:
        wf_pos, wf_neg = _workflow_prompts(workflow)
        positive = wf_pos or positive
        negative = negative or wf_neg
    result.update(positive=positive, negative=negative, negative_zeroed=zeroed)
    for node_id in order:
        node = nodes[node_id]
        kind, inputs = node["class_type"], _dict(node.get("inputs"))
        model_kind = kind if kind in MODEL_LOADERS else next(
            (loader for loader in ("UNETLoader", "VAELoader") if kind.startswith("SeedVR2") and loader in kind), ""
        )
        if model_kind:
            category, keys = MODEL_LOADERS[model_kind]
            extra = {key: inputs[key] for key in ("clip_type", "weight_dtype", "device") if key in inputs}
            if category == "clip" and "type" in inputs:
                extra.setdefault("clip_type", inputs["type"])
            names = [_string(inputs.get(key)) for key in keys] if (len(keys) > 1 and kind in MULTI_KEY_LOADERS) else [_first_text(inputs, *keys)]
            for name in filter(None, names):
                result["models"].append(dict(category=category, name=name, node_id=node_id,
                                             class_type=kind, extra=extra))
        for name, model, clip, active in _lora_entries(kind, inputs):
            if not name or name.lower() in ("none", "none.safetensors"):
                continue
            model = 1 if model is None else model
            result["loras"].append(dict(name=name, strength_model=model, strength_clip=model if clip is None else clip,
                                        active=active, node_id=node_id, class_type=kind))
        if kind.startswith(TRIGGER):
            result["trigger_words"].extend(_trigger_words(inputs))
    result["trigger_words"] = list(dict.fromkeys(result["trigger_words"]))
    result["lora_manager_syntax"] = _lora_syntax(result["loras"])


NOVELAI_PARAMS = ("steps", "scale", "seed", "sampler", "noise_schedule", "width", "height", "sm", "sm_dyn", "cfg_rescale")


def _novelai(result, text, comment):
    src, software = _string(text.get("Source")), _string(text.get("Software"))
    if not src and software.casefold().startswith("novelai diffusion"):
        src = software
    description = _string(text.get("Description"))
    signature = f"{src} {software}"
    caption = _dict(_dict(comment.get("v4_prompt")).get("caption"))
    negative = _dict(_dict(comment.get("v4_negative_prompt")).get("caption"))
    is_novelai = (bool(caption or negative) or "novelai" in signature.casefold()
                  or ("uc" in comment and ("steps" in comment or "sampler" in comment)))
    if not is_novelai or not (comment or description):
        return False
    version = re.search(r"\bV(?:ersion\s*)?([345](?:\.\d+)?)\b", signature, re.I)
    label = f"NovelAI V{version[1]}" if version else "NovelAI V4" if caption or negative else "NovelAI"
    params = {("cfg" if key == "scale" else key): comment[key] for key in NOVELAI_PARAMS if key in comment}
    chars = _characters(caption)
    positive_text = _string(caption.get("base_caption")) or _string(comment.get("prompt")) or description
    if not positive_text and chars:
        positive_text = "\n".join(c["caption"] for c in chars if c.get("caption"))
    result.update(
        engine="novelai", engine_label=label, params=params,
        positive=positive_text,
        negative=_string(negative.get("base_caption")) or _string(comment.get("uc")),
    )
    result["novelai"] = {
        "source": src, "software": software, "description": description,
        "base_caption": _string(caption.get("base_caption")),
        "characters": chars, "negative_characters": _characters(negative),
    }
    stage = {key: value for key, value in params.items()
             if key in ("steps", "cfg", "seed", "sampler", "width", "height")}
    if "noise_schedule" in params:
        stage["scheduler"] = params["noise_schedule"]
    if stage:
        result["pipeline"] = [dict(stage, type="sampler", class_type=label)]
    return True


def _characters(caption):
    characters = []
    for value in _items(caption.get("char_captions")):
        item = _dict(value)
        if text := _string(item.get("char_caption")):
            centers = [{"x": center["x"], "y": center["y"]} for center in _items(item.get("centers"))
                       if isinstance(center, dict) and all(
                           (number := _number(center.get(axis))) is not None and 0 <= number <= 1 for axis in ("x", "y")
                       )]
            characters.append({"caption": text, "centers": centers})
    return characters


PARAM_PAIR = re.compile(r'(?:^|,\s*)([\w][\w /.+()_-]*?):\s*("(?:\\.|[^"\\])*"|[^,]+)')


def _a1111(result, value):
    value = _string(value)
    matches = list(re.finditer(r"(?m)^\s*(Steps:\s*\d+[^\r\n]*)", value))
    if not matches:
        return False
    settings = matches[-1]
    lines = value[:settings.start()].strip()
    negative = re.search(r"(?m)^Negative prompt:\s*", lines)
    positive = lines if negative is None else lines[:negative.start()].strip()
    negative = "" if negative is None else lines[negative.end():].strip()
    params = {}
    for key, item in PARAM_PAIR.findall(settings[1]):
        params[key.strip()] = _json_value(item) if item.startswith('"') else item.strip()
    result.update(engine="a1111", engine_label="A1111", positive=positive, negative=negative, params=params)
    if model := params.get("Model"):
        result["models"].append(dict(category="checkpoint", name=model, node_id=None, class_type="A1111", extra={}))
    stage = {key: params[field] for key, field in (
        ("steps", "Steps"), ("sampler", "Sampler"), ("scheduler", "Schedule type"),
        ("cfg", "CFG scale"), ("seed", "Seed"), ("denoise", "Denoising strength"),
    ) if field in params}
    if size := re.fullmatch(r"(\d+)\s*[xX×]\s*(\d+)", params.get("Size", "")):
        stage.update(width=int(size[1]), height=int(size[2]))
    result["pipeline"] = [dict(stage, type="sampler", class_type="A1111")]
    return True


def _swarmui(result, value):
    if not (isinstance(value, dict) and isinstance(value.get("sui_image_params"), dict)):
        return False
    sui = value["sui_image_params"]
    positive = _string(sui.get("prompt"))
    negative = _string(sui.get("negativeprompt"))
    params = {}
    for key in ("steps", "cfgscale", "seed", "sampler", "scheduler", "width", "height", "model"):
        if key in sui and sui[key] not in (None, ""):
            params["cfg" if key == "cfgscale" else key] = sui[key]
    result.update(engine="swarmui", engine_label="SwarmUI", positive=positive, negative=negative, params=params)
    if model := _string(sui.get("model")):
        result["models"].append(dict(category="checkpoint", name=model, node_id=None, class_type="SwarmUI", extra={}))
    stage = {key: params[key] for key in ("steps", "cfg", "seed", "sampler", "scheduler", "width", "height") if key in params}
    if stage:
        result["pipeline"] = [dict(stage, type="sampler", class_type="SwarmUI")]
    return True


def _diagnostics(filename, info, plain_jfif):
    stem = filename.rsplit(".", 1)[0]
    platform_name = re.search(r"(?:_(?:720|1080)$|^[a-f0-9]{32}$)", stem, re.I)
    basic_png = info["format"] == "PNG" and set(info["png_chunks"]) <= {
        "IHDR", "IEND", "gAMA", "cHRM", "bKGD", "orNT", "sRGB", "pHYs",
    }
    if platform_name and (basic_png or plain_jfif):
        return [{
            "cause_code": "platform_reencoded",
            "zh-CN": "此图可能被社交应用重新编码，生成元数据可能已被剥离。请索取原图，或让发送方以文件或文档形式传输。",
            "en": "A social app may have re-encoded this image and stripped its generation metadata. Ask for the original image or have it sent as a file or document.",
        }]
    return [{
        "cause_code": "no_generation_metadata",
        "zh-CN": "未找到可识别的生成元数据。请尝试使用生成器直接保存的原图。",
        "en": "No recognizable generation metadata was found. Try the original file saved directly by the generator.",
    }]


def inspect_image_bytes(raw_bytes: bytes, filename: str = "") -> dict:
    """Inspect an image without writing it to disk."""
    info, text, stealth, exif, plain_jfif = _read_metadata(raw_bytes)
    filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    lower_keys = {key.casefold(): key for key in (*RAW_KEYS[:4], "Source", "Software", "Description")}
    text = {lower_keys.get(key.casefold(), key): value for key, value in text.items()}
    if stealth:
        payload = stealth["payload"]
        if isinstance(payload, dict) and isinstance(payload.get("prompt"), str) and (
            "steps" in payload or "v4_prompt" in payload or "uc" in payload
        ):
            text.setdefault("Comment", payload)
        for key, value in _dict(payload).items():
            if key.casefold() in lower_keys:
                text.setdefault(lower_keys[key.casefold()], value)
    values = {key: _json_value(text[key]) for key in RAW_KEYS[:4] if key in text}
    values.update({key: value for key, value in (("stealth", stealth), ("exif", exif)) if value})
    nodes = {str(key): node for key, node in _dict(values.get("prompt")).items()
             if isinstance(node, dict) and isinstance(node.get("class_type"), str)}
    workflow = _dict(values.get("workflow"))
    if not (isinstance(workflow.get("nodes"), list) and isinstance(workflow.get("links"), list)):
        workflow = {}
    result = dict(
        engine="none", engine_label="No Metadata", image=dict(info, filename=filename, size_bytes=len(raw_bytes)),
        models=[], loras=[], trigger_words=[], lora_manager_syntax="", positive="", negative="",
        negative_zeroed=False, params={}, pipeline=[], graph=None, diagnostics=[],
        raw=_sanitize(values),
    )
    if workflow or nodes:
        _comfy(result, nodes, workflow)
        if not result["positive"] and values.get("parameters"):
            param_val = values["parameters"]
            temp = dict(models=[], pipeline=[])
            if _swarmui(temp, param_val) or (isinstance(param_val, str) and _a1111(temp, param_val)):
                result["positive"] = temp.get("positive", "")
                result["negative"] = result["negative"] or temp.get("negative", "")
        if workflow:
            try:
                result["workflow_json"] = json.dumps(workflow, ensure_ascii=True, allow_nan=False)
            except (ValueError, RecursionError):
                result["workflow_json"] = None
    elif (not _novelai(result, text, _dict(values.get("Comment")))
          and not _swarmui(result, values.get("parameters"))
          and not _a1111(result, values.get("parameters"))):
        result["diagnostics"] = _diagnostics(filename, info, plain_jfif)
    # JSON numbers above the browser's integer precision would round on display.
    for settings in [result["params"], *result["pipeline"]]:
        if type(settings.get("seed")) is int and abs(settings["seed"]) >= 2**53:
            settings["seed"] = str(settings["seed"])
    return result


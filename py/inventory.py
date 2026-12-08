"""Cache filenames from ComfyUI's registered model directories."""

import os
from pathlib import Path
from threading import RLock

try:
    import folder_paths
except ImportError:
    folder_paths = None


CATEGORIES = {
    "lora": ("loras",),
    "unet": ("diffusion_models", "unet"),
    "checkpoint": ("checkpoints",),
    "clip": ("text_encoders", "clip"),
    "vae": ("vae",),
    "upscaler": ("upscale_models",),
}
EXTENSIONS = {".safetensors", ".sft", ".ckpt", ".pt", ".pth", ".bin", ".gguf", ".onnx"}
_lock = RLock()
_roots = None
_index = None


def set_custom_roots(roots_dict):
    """Override folder_paths with a mapping of directory keys to root paths."""
    global _roots, _index
    with _lock:
        _roots = None if roots_dict is None else {
            key: (value,) if isinstance(value, (str, os.PathLike)) else tuple(value)
            for key, value in roots_dict.items()
        }
        _index = None


def _stem(name):
    name = name.strip().replace("\\", "/").casefold().lstrip("./")
    suffix = Path(name).suffix
    return name[:-len(suffix)] if suffix in EXTENSIONS else name


def _folder_roots(key):
    if _roots is not None:
        return _roots.get(key, ())
    if folder_paths is not None:
        try:
            return folder_paths.get_folder_paths(key)
        except KeyError:
            pass
    return ()


def refresh():
    """Rebuild the index and return counts, with no absolute paths."""
    global _index
    with _lock:
        index = {}
        for category, keys in CATEGORIES.items():
            paths = {}
            basenames = {}
            roots = dict.fromkeys(
                Path(root).resolve() for key in (*keys, category) for root in _folder_roots(key)
            )
            inaccessible = False

            def mark_error(error):
                nonlocal inaccessible
                if not isinstance(error, FileNotFoundError):
                    inaccessible = True

            for root in roots:
                visited = set()
                for directory, subdirs, files in os.walk(root, onerror=mark_error, followlinks=True):
                    try:
                        resolved = Path(directory).resolve()
                    except (OSError, RuntimeError):
                        subdirs.clear()
                        inaccessible = True
                        continue
                    if resolved in visited:
                        subdirs.clear()
                        continue
                    visited.add(resolved)
                    subdirs.sort()
                    for filename in sorted(files):
                        if Path(filename).suffix.casefold() not in EXTENSIONS:
                            continue
                        relative = (Path(directory) / filename).relative_to(root).as_posix()
                        key = _stem(relative)
                        paths.setdefault(key, relative)
                        basenames.setdefault(key.rsplit("/", 1)[-1], relative)
            index[category] = (paths, basenames, bool(roots) and not inaccessible)
        _index = index
        return get_stats()


def get_stats():
    with _lock:
        if _index is None:
            return refresh()
        counts = {key: len(paths) for key, (paths, _, _) in _index.items()}
        return {
            "total": sum(counts.values()),
            "categories": counts,
            "available": any(available or paths for paths, _, available in _index.values()),
        }


def annotate_models(result: dict) -> dict:
    with _lock:
        if _index is None:
            refresh()
        index = _index
    counts = dict.fromkeys(("found", "missing", "unknown"), 0)
    for collection in ("models", "loras"):
        for item in result.get(collection, ()):
            category = "lora" if collection == "loras" else item.get("category")
            paths, basenames, available = index.get(category, ({}, {}, False))
            key = _stem(item["name"])
            path = paths.get(key) or basenames.get(key.rsplit("/", 1)[-1])
            status = "found" if path else "missing" if available and key else "unknown"
            item.update(local_status=status, local_path=path)
            counts[status] += 1
    result["inventory_summary"] = counts
    return result

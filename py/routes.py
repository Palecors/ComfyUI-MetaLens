"""HTTP endpoints mounted on ComfyUI's PromptServer."""

import asyncio
import json
from pathlib import Path
import sys

from aiohttp import BodyPartReader, ClientError, web

from . import inventory
from .parser import inspect_image_bytes

APP_DIR = (Path(__file__).resolve().parents[1] / "web" / "app").resolve()
MAX_UPLOAD = 64 * 1024 * 1024


def _error(code, status):
    return web.json_response({"success": False, "error": code}, status=status)


async def index(request):
    return web.FileResponse(APP_DIR / "index.html", headers={"Cache-Control": "no-cache"})


async def static_file(request):
    try:
        path = (APP_DIR / request.match_info["filename"]).resolve()
        if path.is_relative_to(APP_DIR) and path.is_file():
            return web.FileResponse(path, headers={"Cache-Control": "no-cache"})
    except (OSError, ValueError, RuntimeError):
        pass
    return _error("not_found", 404)


async def health(request):
    stats = await asyncio.to_thread(inventory.get_stats)
    return web.json_response({"success": True, "version": "1.0.0", "stats": stats})


async def refresh_index(request):
    stats = await asyncio.to_thread(inventory.refresh)
    return web.json_response({"success": True, "stats": stats})


def _inspect(data, filename):
    return inventory.annotate_models(inspect_image_bytes(data, filename))


async def inspect(request):
    if request.content_type != "multipart/form-data":
        return _error("expected_multipart", 415)
    if request.content_length is not None and request.content_length > MAX_UPLOAD + 64 * 1024:
        return _error("file_too_large", 413)
    try:
        reader = await request.multipart()
        field = None
        while (part := await reader.next()) is not None:
            if isinstance(part, BodyPartReader) and part.name == "file":
                field = part
                break
        if field is None or not field.filename:
            return _error("missing_file", 400)
        data = bytearray()
        while chunk := await field.read_chunk(64 * 1024):
            if len(data) + len(chunk) > MAX_UPLOAD:
                return _error("file_too_large", 413)
            data.extend(chunk)
    except (AssertionError, ValueError, ClientError, OSError):
        return _error("invalid_upload", 400)
    try:
        result = await asyncio.to_thread(_inspect, bytes(data), field.filename)
    except ValueError:
        return _error("invalid_image", 422)
    return web.json_response({"success": True, **result}, dumps=_json)


def _json(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def register_routes():
    server = sys.modules.get("server")
    if server is None or getattr(server.PromptServer, "instance", None) is None:
        return

    routes = server.PromptServer.instance.routes
    if any(route.path == "/api/metalens/health" for route in routes):
        return
    routes.get("/metalens")(index)
    routes.get("/meta-lens")(index)
    routes.get("/metalens_static/{filename:.*}")(static_file)
    routes.get("/api/metalens/health")(health)
    routes.post("/api/metalens/refresh-index")(refresh_index)
    routes.post("/api/metalens/inspect")(inspect)

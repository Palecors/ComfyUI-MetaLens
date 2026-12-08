"""ComfyUI extension entry point."""

import logging

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
WEB_DIRECTORY = "./web/comfyui"

try:
    from .py.routes import register_routes

    register_routes()
except Exception:
    logging.getLogger(__name__).debug("MetaLens routes unavailable", exc_info=True)

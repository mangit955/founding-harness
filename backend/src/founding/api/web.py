"""Serve the built React app from the API, so one container and one origin serve both.

Only page routes return `index.html` (the client router takes over from there). API paths are
never shadowed: an unknown `/public/...` URL still gets the API's JSON 404.
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

# Top-level paths owned by the client router.
PAGE_PREFIXES = ("chat",)


def mount_web(app: FastAPI, web_dir: Path) -> bool:
    """Serve the app from `web_dir` if it has been built. Returns whether it was mounted."""
    index = web_dir / "index.html"
    if not index.is_file():
        return False

    app.mount("/assets", StaticFiles(directory=web_dir / "assets"), name="assets")

    async def page() -> FileResponse:
        # Hashed assets are cached forever; the page itself must always be revalidated.
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    app.add_api_route("/", page, include_in_schema=False)
    for prefix in PAGE_PREFIXES:
        app.add_api_route(f"/{prefix}/{{rest:path}}", page, include_in_schema=False)
    return True

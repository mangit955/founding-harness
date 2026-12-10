from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

PAGE_PREFIXES = ("chat", "admin")


def mount_web(app: FastAPI, web_dir: Path) -> bool:
    index = web_dir / "index.html"
    if not index.is_file():
        return False

    app.mount("/assets", StaticFiles(directory=web_dir / "assets"), name="assets")

    async def page() -> FileResponse:
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    app.add_api_route("/", page, include_in_schema=False)
    for prefix in PAGE_PREFIXES:
        app.add_api_route(f"/{prefix}", page, include_in_schema=False)
        app.add_api_route(f"/{prefix}/{{rest:path}}", page, include_in_schema=False)
    return True

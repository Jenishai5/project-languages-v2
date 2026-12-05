import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from langapp.api.main import app as api

STATIC_DIR = Path(os.environ.get("FRONTEND_DIR", "/app/static"))


def create_app(static_dir: Path = STATIC_DIR) -> FastAPI:
    site = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    site.mount("/api", api)
    root = static_dir.resolve()

    @site.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        index = root / "index.html"
        if not index.is_file():
            raise HTTPException(status_code=404, detail="The frontend is not built.")
        wanted = (root / path).resolve()
        if path and wanted.is_file() and wanted.is_relative_to(root):
            return FileResponse(wanted)
        if Path(path).suffix:
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(index)

    return site


app = create_app()

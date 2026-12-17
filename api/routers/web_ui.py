"""The web UI (G187, the Windows desktop app's first slice): chat, search and pages in a browser, served by the backend.

`GET /ui/` answers the page and `GET /ui/<file>` its scripts and styles, all from `api/web/`, a folder of plain files
with no build step (the Homebrew formula ships `api/`, so every install carries it). These paths are open
(`auth._OpenPaths`): they hold no memory, only code. Every word of the memory the page shows comes from the same routes
the Mac app calls, with the page's own device token (`POST /pair`, a code the person types: ruling 32, no link carries
it).

Headers: a content security policy that allows this origin and nothing else (no outside script, style, font or fetch:
the network rails' three gates stay the only way out, and the page fetches nothing to draw a card), never framed, no
referrer, and `no-cache` so an update is seen on the next load. Only files that exist under `api/web/`, by an
allowlisted suffix, are served; anything else is a 404, never a listing.

The graph (slice 3) is the Mac app's own `graph.js` and its d3, never a second graph: `GET /ui/graph/<file>` serves
those two files from `api/web/graph/` where an install packaged them there (the Homebrew formula and the release
backend copy them in), else from the app's folder in this checkout (a git install, as on Windows). They run in a frame
of this origin (`graph.html`, the one page that may be framed, and only by this origin); `graph-bridge.js` stands in for
WebKit's message handler there.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

router = APIRouter()

#: The folder the page is served from.
WEB_DIR = Path(__file__).resolve().parent.parent / "web"

#: What a file under `api/web/` may be served as, by suffix. Anything else (a test, a README) is never served.
MEDIA_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}

#: The Mac app's graph files, in the order looked for: an install's packaged copy, then this checkout's app folder.
GRAPH_DIRS = (
    WEB_DIR / "graph",
    WEB_DIR.parent.parent / "app" / "CicadaApp" / "Sources" / "CicadaApp" / "Resources" / "graph",
)
#: The only files served from the graph folder.
GRAPH_FILES = frozenset({"graph.js", "d3.v7.min.js"})
#: The one page that may be framed, and only by this origin: the graph's frame.
FRAMED = frozenset({"graph.html"})

#: This origin only. `img-src blob:` is for pictures the page fetches with its token and shows as object URLs;
#: `data:` for the inline icons. `connect-src 'self'`: the page talks to this backend and nowhere else.
#: `frame-src 'self'`: the graph's frame, of this origin.
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'; "
       "font-src 'self'; manifest-src 'self'; frame-src 'self'; base-uri 'none'; form-action 'none'; "
       "frame-ancestors 'none'")

HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}


def graph_dir() -> Path | None:
    """The folder the graph files are served from: the first of :data:`GRAPH_DIRS` that holds every one of them."""
    for folder in GRAPH_DIRS:
        if all((folder / f).is_file() for f in GRAPH_FILES):
            return folder
    return None


def resolve(name: str) -> Path | None:
    """The file `name` names under `api/web/`, or None: a hidden part, a path that leaves the folder, a folder, a
    missing file or a suffix not in :data:`MEDIA_TYPES`. `graph/<file>` is one of :data:`GRAPH_FILES` from
    :func:`graph_dir`, and nothing else in that folder."""
    parts = [p for p in name.replace("\\", "/").split("/") if p]
    if not parts or any(p.startswith(".") or p in ("..",) for p in parts) or parts[0] == "test":
        return None
    if parts[0] == "graph":
        folder = graph_dir()
        if len(parts) != 2 or parts[1] not in GRAPH_FILES or folder is None:
            return None
        return folder / parts[1]
    root = WEB_DIR.resolve()
    path = (root / Path(*parts)).resolve()
    if root not in path.parents or not path.is_file() or path.suffix.lower() not in MEDIA_TYPES:
        return None
    return path


def _file(path: Path) -> FileResponse:
    headers = dict(HEADERS)
    if path.parent == WEB_DIR and path.name in FRAMED:
        headers["Content-Security-Policy"] = CSP.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
        headers["X-Frame-Options"] = "SAMEORIGIN"
    return FileResponse(path, media_type=MEDIA_TYPES[path.suffix.lower()], headers=headers)


@router.get("/ui", include_in_schema=False)
async def ui_root():
    return RedirectResponse("/ui/", status_code=308)


@router.get("/ui/", include_in_schema=False)
async def ui_index():
    path = resolve("index.html")
    if path is None:
        raise HTTPException(status_code=404, detail="The web UI is not installed here.")
    return _file(path)


@router.get("/ui/{name:path}", include_in_schema=False)
async def ui_file(name: str):
    path = resolve(name)
    if path is None:
        raise HTTPException(status_code=404, detail="Not found.")
    return _file(path)

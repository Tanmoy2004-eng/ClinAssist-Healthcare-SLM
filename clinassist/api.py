"""FastAPI app - bind to 127.0.0.1 only (see run.py)."""
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel

from . import config, netguard, selfcheck
from .dictionary import add_user_alias
from .pipeline import explain, get_dictionary
from .preprocess import read_file, read_pages_ex
from .storage import Store
from .document_filter import select

netguard.install()
app = FastAPI(title="Offline Clinical Document Assistant", docs_url=None, redoc_url=None)
_store = None


def store():
    global _store
    if _store is None:
        _store = Store()
    return _store


def user(authorization: str = Header(default="")):
    return store().who(authorization.replace("Bearer ", ""))


def need(role_set):
    def dep(u=Depends(user)):
        if not u or u[1] not in role_set:
            raise HTTPException(401, "login required with a permitted role")
        return u
    return dep


class ExplainIn(BaseModel):
    text: str
    polish: bool = False
    document: bool = False


class LoginIn(BaseModel):
    username: str
    password: str


class ResolveIn(BaseModel):
    action: str
    edited: dict | None = None
    alias: dict | None = None      # {"section":"frequencies","code":"BD","alias":"b/d"}


def _run(text, polish, u, document=False):
    if document:
        text = select(text, get_dictionary())
    out = explain(text, use_llm=polish)
    for r in out["results"]:
        if config.QUEUE_ENABLED and r["needs_human_review"]:
            r["review_ticket"] = store().enqueue(r)
        store().audit(u[1] if u else "anonymous", "explain", r["confidence"], "review" if r["needs_human_review"] else "ok") if (config.QUEUE_ENABLED or u) else None
    return out


@app.post("/api/explain")
def api_explain(body: ExplainIn, u=Depends(user)):
    if config.REQUIRE_LOGIN_FOR_EXPLAIN and not u:
        raise HTTPException(401, "login required")
    if len(body.text) > 50_000:
        raise HTTPException(413, "text too long")
    return _run(body.text, body.polish, u, body.document)


@app.post("/api/explain-file")
async def api_explain_file(file: UploadFile = File(...), u=Depends(user)):
    if config.REQUIRE_LOGIN_FOR_EXPLAIN and not u:
        raise HTTPException(401, "login required")
    data = await file.read()
    if len(data) > 5_000_000:
        raise HTTPException(413, "file too large")
    try:
        text = await run_in_threadpool(read_file, file.filename or "", data)   # OCR can take a few seconds
        return _run(text, False, u, True)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    except Exception as e:                       # damaged file, OCR failure, etc. -> readable message, not a bare 500
        raise HTTPException(400, f"Could not read this file ({type(e).__name__}: {e})")


@app.post("/api/extract-file")
async def api_extract_file(file: UploadFile = File(...), mode: str = Form("printed"), u=Depends(user)):
    """Step 1 for uploads: read the file (OCR if scanned) and return the text PAGE BY PAGE so the user can
    check/correct it before pressing Explain. Nothing is stored."""
    if config.REQUIRE_LOGIN_FOR_EXPLAIN and not u:
        raise HTTPException(401, "login required")
    data = await file.read()
    if len(data) > 5_000_000:
        raise HTTPException(413, "file too large")
    try:
        if mode not in {"printed", "handwritten"}:
            raise RuntimeError("Invalid recognition mode")
        pages, source, engine = await run_in_threadpool(read_pages_ex, file.filename or "", data, mode)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(400, f"Could not read this file ({type(e).__name__}: {e})")
    return {"filename": file.filename, "source": source, "mode": mode, "engine": engine,
            "pages": [{"page": i + 1, "text": t} for i, t in enumerate(pages)]}


class ReviewTickets(BaseModel):
    tickets: list[str]


@app.post("/api/review-progress")
def review_progress(body: ReviewTickets):
    if len(body.tickets) > 500:
        raise HTTPException(400, "too many tickets")
    return store().progress(body.tickets)


@app.post("/api/login")
def api_login(body: LoginIn):
    tok = store().login(body.username, body.password)
    if not tok:
        raise HTTPException(401, "bad credentials")
    return {"token": tok}


@app.get("/api/review")
def api_review(u=Depends(need({"reviewer", "admin"}))):
    return store().queue()


@app.post("/api/review/{item_id}")
def api_resolve(item_id: int, body: ResolveIn, u=Depends(need({"reviewer", "admin"}))):
    store().resolve(item_id, u[0], body.action, body.edited)
    if body.alias:
        if u[1] != "admin":
            raise HTTPException(403, "only admin may change the dictionary")
        try:
            add_user_alias(**body.alias)
        except ValueError as e:
            raise HTTPException(400, str(e))
        get_dictionary(reload=True)
        store().audit(u[1], "dictionary_alias_added")
    return {"ok": True}


@app.post("/api/logout")
def api_logout(authorization: str = Header(default="")):
    store().logout(authorization.replace("Bearer ", ""))
    return {"ok": True}


@app.get("/review")
def review_page():
    return FileResponse(config.STATIC_DIR / "review.html")


@app.get("/api/review-status")
def review_status(u=Depends(need({"reviewer", "admin"}))):
    return {"enabled": config.QUEUE_ENABLED, "key_configured": bool(store().key)}


@app.get("/api/selfcheck")
def api_selfcheck():
    c = selfcheck.run()
    return {"ok": selfcheck.ok(c), "checks": c}


@app.get("/")
def index():
    return FileResponse(config.STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")

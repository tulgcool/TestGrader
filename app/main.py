"""TestGrader FastAPI backend: project CRUD, file uploads, graded-PDF serving,
and WebSocket streaming for one-click grading and chat (global + project)."""
import os
import sys

from fastapi import FastAPI, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from . import projects, preflight, claude_bridge, updater
from .version import __version__

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
VENV_PY = sys.executable  # the venv python running this app

app = FastAPI(title="TestGrader")


@app.get("/", response_class=HTMLResponse)
def index():
    with open(os.path.join(STATIC, "index.html"), encoding="utf-8") as f:
        return f.read()


@app.get("/api/preflight")
def api_preflight():
    return preflight.check()


@app.get("/api/version")
def api_version():
    return {"version": __version__}


@app.get("/api/update/check")
def api_update_check():
    return updater.check()


@app.post("/api/update/apply")
def api_update_apply():
    # Sync def -> runs in a threadpool, so the blocking download doesn't stall the
    # event loop. On success this schedules the app to exit and relaunch.
    return updater.apply()


@app.get("/api/projects")
def api_projects():
    return projects.list_projects()


@app.post("/api/projects")
async def api_create(payload: dict):
    name = (payload or {}).get("name", "").strip()
    if not name:
        return JSONResponse({"error": "name required"}, status_code=400)
    projects.create_project(name)
    return projects.load_config(name)


@app.get("/api/projects/{name}")
def api_project(name: str):
    return {
        "config": projects.load_config(name),
        "files": projects.list_files(name),
        "students": projects.students(name),
    }


@app.post("/api/projects/{name}/config")
def api_save_config(name: str, cfg: dict):
    return projects.save_config(name, cfg)


@app.delete("/api/projects/{name}")
def api_delete_project(name: str):
    return {"ok": projects.delete_project(name)}


@app.post("/api/projects/{name}/upload")
async def api_upload(name: str, role: str, files: list[UploadFile]):
    saved = []
    for f in files:
        data = await f.read()
        projects.save_upload(name, role, f.filename, data)
        saved.append(f.filename)
    return {"saved": saved, "files": projects.list_files(name)}


@app.delete("/api/projects/{name}/file")
def api_delete_file(name: str, role: str, filename: str):
    return {"ok": projects.delete_file(name, role, filename)}


@app.get("/api/projects/{name}/graded/{filename}")
def api_graded(name: str, filename: str):
    path = os.path.join(projects.project_path(name), "graded",
                        os.path.basename(filename))
    if not os.path.isfile(path):
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(path, media_type="application/pdf")


def _grade_prompt(name):
    cfg = projects.load_config(name)
    lang = cfg.get("language", "he")
    side = cfg.get("margin_side", "right")
    raw = cfg.get("points")
    if isinstance(raw, dict) and raw:  # legacy projects stored a qid->max dict
        pts = ", ".join(f"{k}: {v}" for k, v in raw.items())
    elif isinstance(raw, str):
        pts = raw.strip()
    else:
        pts = ""
    pts_note = (
        f"The teacher provided a point override — use these values instead of any "
        f"printed on the exam: {pts}."
        if pts else
        "Take the points for each sub-question from the exam itself — they are printed "
        "next to each question; read them during the rubric pass (no extra cost)."
    )
    scripts = projects.SKILL_SCRIPTS
    bc = os.path.join(scripts, "build_cache.py")
    an = os.path.join(scripts, "annotate.py")
    return (
        "Grade every student test in this project, following the grade-tests "
        "skill's workflow and token-efficiency rules. The current working "
        "directory is the project root.\n"
        f"1) Build the cache: `{VENV_PY} {bc} .`\n"
        "2) Read build/questions/*.jpg and build/solution/*.jpg ONCE to fix the "
        f"rubric. {pts_note}\n"
        "3) For each student, read build/prepped/<student>/*.jpg in a single pass "
        f"and write grading/<student>.json (margin_side='{side}', comments in "
        f"language '{lang}', schema per the skill).\n"
        f"4) For each student run: `{VENV_PY} {an} grading/<student>.json`\n"
        "5) Report each student's total and the main deductions, concisely."
    )


@app.websocket("/ws/grade")
async def ws_grade(ws: WebSocket):
    await ws.accept()
    try:
        params = await ws.receive_json()
        name = params.get("project")
        if not name:
            await ws.send_json({"kind": "error", "error": "project required"})
            return
        cwd = projects.project_path(name)
        async for ev in claude_bridge.run(_grade_prompt(name), cwd=cwd,
                                          autonomous=True):
            await ws.send_json(ev)
        await ws.send_json({"kind": "complete"})
    except WebSocketDisconnect:
        pass
    except Exception as e:  # surface unexpected errors to the UI
        try:
            await ws.send_json({"kind": "error", "error": str(e)})
        except Exception:
            pass


@app.websocket("/ws/chat")
async def ws_chat(ws: WebSocket):
    await ws.accept()
    session_id = None
    try:
        while True:
            msg = await ws.receive_json()
            text = msg.get("message", "")
            name = msg.get("project")  # None => global chat
            session_id = msg.get("session_id") or session_id
            cwd = projects.project_path(name) if name else os.path.expanduser("~")
            async for ev in claude_bridge.run(text, cwd=cwd, session_id=session_id,
                                             autonomous=bool(name)):
                if ev.get("kind") == "session":
                    session_id = ev["session_id"]
                await ws.send_json(ev)
            await ws.send_json({"kind": "turn_done", "session_id": session_id})
    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await ws.send_json({"kind": "error", "error": str(e)})
        except Exception:
            pass


# static assets (after routes so they don't shadow /api)
if os.path.isdir(STATIC):
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

import asyncio
import json
import os
import sys
from datetime import datetime
from typing import Any, Dict

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from .bridge import start_task, get_task_state, list_messages, list_artifacts, get_artifact_path
from .settings import get_settings, set_settings
from .agent_card import get_agent_card


app = FastAPI(title="MAS Legislative A2A Adapter")


@app.post("/a2a")
async def jsonrpc(request: Request):
    body = await request.json()
    method = body.get("method")
    params = body.get("params", {}) or {}
    rid = body.get("id")

    try:
        if method == "tasks.create":
            result = await start_task(params)
        elif method == "tasks.get":
            result = await get_task_state(params["task_id"])  # type: ignore[index]
        elif method == "messages.list":
            result = await list_messages(params["task_id"], params.get("since"))  # type: ignore[index]
        elif method == "artifacts.list":
            result = await list_artifacts(params["task_id"])  # type: ignore[index]
        elif method == "artifacts.get":
            path = await get_artifact_path(params["task_id"], params["artifact_id"])  # type: ignore[index]
            # Return a presigned-like data structure and allow download via route
            result = {"artifact_id": params["artifact_id"], "path": path, "download_url": f"/a2a/download/{params['task_id']}/{params['artifact_id']}"}
        elif method == "settings.get":
            result = get_settings()
        elif method == "settings.set":
            updates = params.get("updates", {})
            result = set_settings(updates if isinstance(updates, dict) else {})
        else:
            return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found"}}, status_code=400)
        return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": result})
    except Exception as e:  # pragma: no cover
        return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": str(e)}}, status_code=500)


@app.get("/a2a/events/{task_id}")
async def events(task_id: str):
    from .bridge import get_event_queue

    queue = get_event_queue(task_id)
    if queue is None:
        raise HTTPException(status_code=404, detail="task not found")

    async def _event_stream():
        # Stream Server-Sent Events for the task
        while True:
            event = await queue.get()
            if event == "__A2A_EOF__":
                yield "event: end\n\n"
                break
            data = json.dumps(event, ensure_ascii=False)
            yield f"data: {data}\n\n"

    return StreamingResponse(_event_stream(), media_type="text/event-stream")


@app.get("/.well-known/agent.json")
async def agent_card():
    return JSONResponse(get_agent_card())


@app.get("/a2a/download/{task_id}/{artifact_id}")
async def download(task_id: str, artifact_id: str):
    path = await get_artifact_path(task_id, artifact_id)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="artifact not found")
    return FileResponse(path, filename=os.path.basename(path))


# Serve reports directory for convenience (read-only)
REPORTS_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.dirname(__file__)), "..", "reports"))
if os.path.isdir(REPORTS_DIR):
    app.mount("/reports", StaticFiles(directory=REPORTS_DIR), name="reports")


def _host_port_from_env() -> tuple[str, int]:
    host = os.environ.get("A2A_HOST", "0.0.0.0")
    try:
        port = int(os.environ.get("A2A_PORT", "8080"))
    except Exception:
        port = 8080
    return host, port


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    host, port = _host_port_from_env()
    uvicorn.run("mas_legislative.a2a.server:app", host=host, port=port, reload=False)



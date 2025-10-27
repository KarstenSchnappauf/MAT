import asyncio
import json
import os
import sys
import uuid
import shutil
from datetime import datetime
from typing import Any, Dict, List, Optional
from pathlib import Path

from fastapi import FastAPI, Request, HTTPException, UploadFile, File, Query
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from .bridge import (
    start_task,
    get_task_state,
    list_messages,
    list_artifacts,
    get_artifact_path,
    get_task_findings,
    cancel_task,
    get_task_event_buffer,
)
from .settings import get_settings, set_settings
from .agent_card import get_agent_card
from .history_store import HistoryStore


app = FastAPI(title="MAS Legislative A2A Adapter")

# CORS configuration for frontend integration
DEFAULT_ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://localhost:3002",
    "http://192.168.2.102:3002",
]
ALLOWED_ORIGINS = [origin.strip() for origin in os.getenv("A2A_ALLOWED_ORIGINS", ",".join(DEFAULT_ALLOWED_ORIGINS)).split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Upload storage configuration
UPLOAD_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "uploads"))
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Feedback storage (simple JSON per task)
FEEDBACK_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "feedback"))
os.makedirs(FEEDBACK_DIR, exist_ok=True)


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
            # Graceful handling für nicht-existierende Tasks
            try:
                result = await list_artifacts(params["task_id"])  # type: ignore[index]
            except Exception as e:
                # Statt Error, gib leere Liste zurück
                result = {"artifacts": []}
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
    except KeyError as e:
        # Missing required parameter
        return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": f"Missing parameter: {str(e)}"}}, status_code=400)
    except Exception as e:  # pragma: no cover
        # Statt 500, gib strukturierten JSON-RPC Error zurück
        return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": str(e)}}, status_code=200)


@app.get("/a2a/events/{task_id}")
async def events(request: Request, task_id: str):
    from .bridge import get_event_queue

    queue = get_event_queue(task_id)
    if queue is None:
        raise HTTPException(status_code=404, detail="task not found")

    last_event_id_header = request.headers.get("last-event-id")
    try:
        last_event_id = int(last_event_id_header) if last_event_id_header else None
    except ValueError:
        last_event_id = None

    def _format_event(event: Dict[str, Any]):
        payload = dict(event)
        event_id = payload.get("event_id")
        event_type = str(payload.get("type") or "message")
        data = json.dumps(payload, ensure_ascii=False)
        if event_id is not None:
            yield f"id: {event_id}\n"
        yield f"event: {event_type}\n"
        yield f"data: {data}\n\n"

    async def _event_stream():
        """Stream Server-Sent Events with explicit event names and replay support."""
        try:
            # Suggest client retry delay in case of disconnects
            yield "retry: 5000\n"
            yield "\n"

            # Replay buffered events that the client may have missed
            buffered_events = get_task_event_buffer(task_id, last_event_id)
            for buffered in buffered_events:
                for chunk in _format_event(buffered):
                    yield chunk

            while True:
                event = await queue.get()
                if event == "__A2A_EOF__":
                    yield "event: end\n"
                    yield "data: {}\n\n"
                    break

                if isinstance(event, dict):
                    for chunk in _format_event(event):
                        yield chunk
                else:
                    # For any legacy string events, emit as generic message
                    payload = {"type": "message", "data": event}
                    for chunk in _format_event(payload):
                        yield chunk
        except asyncio.CancelledError:
            # Client disconnected before the queue was exhausted; just exit cleanly
            return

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


# ===== NEW ENDPOINTS FOR UI INTEGRATION =====

@app.post("/a2a/upload")
async def upload_file(file: UploadFile = File(...)):
    """Upload a file and return file metadata with server path."""
    try:
        # Validate file type
        allowed_types = ["application/pdf", "text/plain", "application/msword", 
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"]
        if file.content_type not in allowed_types:
            raise HTTPException(status_code=400, detail=f"Unsupported file type: {file.content_type}")
        
        # Validate file size (max 50MB)
        max_size = 50 * 1024 * 1024
        file.file.seek(0, 2)
        file_size = file.file.tell()
        file.file.seek(0)
        if file_size > max_size:
            raise HTTPException(status_code=400, detail=f"File too large: {file_size} bytes (max 50MB)")
        
        # Generate unique file ID and save
        file_id = "file_" + uuid.uuid4().hex[:12]
        file_ext = Path(file.filename or "upload.pdf").suffix
        server_filename = f"{file_id}{file_ext}"
        server_path = os.path.join(UPLOAD_DIR, server_filename)
        
        with open(server_path, "wb") as f:
            shutil.copyfileobj(file.file, f)
        
        return JSONResponse({
            "file_id": file_id,
            "name": file.filename,
            "size": file_size,
            "type": file.content_type,
            "server_path": server_path
        })
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/a2a/start")
async def start_analysis(request: Request):
    """Start analysis task with uploaded files and optional prompt."""
    try:
        body = await request.json()
        pdf_ids = body.get("pdf_ids", [])
        
        # Validation: pdf_ids ist required
        if not pdf_ids or not isinstance(pdf_ids, list) or len(pdf_ids) == 0:
            raise HTTPException(status_code=422, detail="pdf_ids is required and must be a non-empty list")
        
        analysis_prompt = body.get("analysis_prompt", "")
        flags = body.get("flags", {})
        selected_agents = body.get("selected_agents", [])
        
        if selected_agents and not isinstance(selected_agents, list):
            raise HTTPException(status_code=422, detail="selected_agents must be a list if provided")
        
        # Resolve file IDs to paths
        pdf_paths = []
        for file_id in pdf_ids:
            # Search UPLOAD_DIR for matching file
            matched = [f for f in os.listdir(UPLOAD_DIR) if f.startswith(file_id)]
            if not matched:
                raise HTTPException(status_code=404, detail=f"File not found: {file_id}")
            pdf_paths.append(os.path.join(UPLOAD_DIR, matched[0]))
        
        # Use first PDF for single-file analysis (MAS CLI supports single PDF)
        pdf_path = pdf_paths[0] if pdf_paths else None
        
        if not pdf_path:
            raise HTTPException(status_code=422, detail="At least one valid PDF file is required")
        
        # Build task params
        params = {
            "pdf_path": pdf_path,
            "prompt": analysis_prompt if analysis_prompt else None,
            "flags": flags,
            "selected_agents": selected_agents or None
        }
        
        # Start task via existing bridge
        result = await start_task(params)
        return JSONResponse(result)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/a2a/task/{task_id}")
async def get_task_snapshot(task_id: str):
    """Get task status snapshot with agents, KPIs, and artifacts."""
    try:
        state = await get_task_state(task_id)
        findings = await get_task_findings(task_id)

        # Compute KPIs from findings
        kpis = _compute_kpis(findings)

        # Extract agent statuses from messages
        agents = _extract_agent_statuses(state.get("messages", []))

        # Enrich snapshot with completion metadata from history store
        completion_payload = None
        try:
            from .history_store import HistoryStore

            record = HistoryStore.instance().get(task_id)
            if record:
                completion_payload = {
                    "duration_seconds": record.get("duration_seconds"),
                    "findings_count": record.get("findings_count"),
                    "artifacts_count": record.get("artifacts_count"),
                    "kpis": record.get("kpis"),
                }
        except Exception:
            completion_payload = None

        response = {
            "task_id": task_id,
            "status": state.get("status"),
            "created_at": state.get("created_at"),
            "started_at": state.get("started_at"),
            "finished_at": state.get("finished_at"),
            "agents": agents,
            "kpis": kpis,
            "artifacts": state.get("artifacts", []),
        }

        if completion_payload:
            response.update(completion_payload)

        return JSONResponse(response)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/a2a/task/{task_id}/conflicts")
async def get_conflicts(
    task_id: str,
    severity: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    q: Optional[str] = Query(None)
):
    """Get filtered conflicts for a task."""
    try:
        findings = await get_task_findings(task_id)
        conflicts = _findings_to_conflicts(findings)
        
        # Apply filters
        if severity and severity != "all":
            conflicts = [c for c in conflicts if c.get("severity") == severity]
        if status and status != "all":
            conflicts = [c for c in conflicts if c.get("status") == status]
        if category and category != "all":
            conflicts = [c for c in conflicts if c.get("category") == category]
        if q:
            q_lower = q.lower()
            conflicts = [c for c in conflicts if 
                        q_lower in c.get("title", "").lower() or 
                        q_lower in c.get("description", "").lower()]
        
        return JSONResponse({"conflicts": conflicts, "total": len(conflicts)})
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/a2a/task/{task_id}/document")
async def get_document(task_id: str):
    """Get document lines and sections for viewer."""
    try:
        from .bridge import get_task_pdf_path
        
        # Prüfe ob Task existiert
        pdf_path = await get_task_pdf_path(task_id)
        
        # Wenn kein PDF-Pfad oder Datei nicht existiert, gib leeres Dokument zurück
        if not pdf_path or not os.path.exists(pdf_path):
            return JSONResponse({
                "lines": [],
                "sections": [],
                "metadata": {"status": "no_document"}
            })
        
        # Load PDF text
        from mas_legislative.tools.pdf_loader import load_pdf
        text = load_pdf(pdf_path)
        lines = text.split("\n")
        
        # Extract sections using FAISS legal sections
        sections = _extract_sections(text)
        
        return JSONResponse({
            "lines": lines,
            "sections": sections,
            "metadata": {"status": "ok", "line_count": len(lines)}
        })
    except Exception as e:
        # Statt 500 Error, gib leeres Dokument zurück
        return JSONResponse({
            "lines": [],
            "sections": [],
            "metadata": {"status": "error", "error": str(e)}
        })


@app.get("/a2a/task/{task_id}/annotations")
async def get_annotations(task_id: str):
    """Get annotations built from findings' anchors and evidence."""
    try:
        findings = await get_task_findings(task_id)
        annotations = _findings_to_annotations(findings)
        
        return JSONResponse({"annotations": annotations, "total": len(annotations)})
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/a2a/task/{task_id}/feedback")
async def create_feedback(task_id: str, request: Request):
    """Create feedback entry for a conflict and save to both JSON and Qdrant."""
    try:
        body = await request.json()
        feedback_id = "fb_" + uuid.uuid4().hex[:12]
        
        feedback_entry = {
            "id": feedback_id,
            "task_id": task_id,
            "conflict_id": body.get("conflict_id"),
            "conflict_title": body.get("conflict_title", ""),
            "feedback_type": body.get("feedback_type"),
            "is_correct": body.get("is_correct"),
            "rating": body.get("rating"),
            "comment": body.get("comment"),
            "correction": body.get("correction"),
            "suggestion": body.get("suggestion"),
            "reviewer": body.get("reviewer", "Anonymous"),
            "created_at": datetime.now().isoformat(),
            "status": "pending"
        }
        
        # Save to feedback JSON file
        feedback_file = os.path.join(FEEDBACK_DIR, f"{task_id}.json")
        existing = []
        if os.path.exists(feedback_file):
            with open(feedback_file, "r") as f:
                existing = json.load(f)
        existing.append(feedback_entry)
        with open(feedback_file, "w") as f:
            json.dump(existing, f, indent=2)
        
        # Save to Qdrant semantic memory for training
        try:
            from mas_legislative.tools.memory_store import get_memory
            mem = get_memory()
            
            # Prepare tags
            tags = ["feedback", feedback_entry["feedback_type"], task_id]
            if feedback_entry.get("conflict_id"):
                tags.append(f"conflict:{feedback_entry['conflict_id']}")
            
            # Calculate score hint from rating
            score_hint = feedback_entry.get("rating", 3) / 5.0 if feedback_entry.get("rating") else None
            
            # Upsert to semantic memory
            mem.semantic.upsert(
                mtype="feedback",
                key=feedback_id,
                value=json.dumps({
                    "task_id": task_id,
                    "conflict_id": feedback_entry["conflict_id"],
                    "conflict_title": feedback_entry.get("conflict_title", ""),
                    "is_correct": feedback_entry["is_correct"],
                    "rating": feedback_entry["rating"],
                    "comment": feedback_entry["comment"],
                    "correction": feedback_entry.get("correction"),
                    "suggestion": feedback_entry.get("suggestion"),
                    "reviewer": feedback_entry["reviewer"]
                }),
                tags=tags,
                agent="feedback_system",
                score_hint=score_hint
            )
        except Exception as mem_err:
            # Log but don't fail if Qdrant save fails
            import sys
            sys.stderr.write(f"⚠️  Failed to save feedback to Qdrant: {mem_err}\n")
        
        return JSONResponse(feedback_entry)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/a2a/task/{task_id}/feedback")
async def list_feedback(task_id: str):
    """List all feedback for a task."""
    try:
        feedback_file = os.path.join(FEEDBACK_DIR, f"{task_id}.json")
        if not os.path.exists(feedback_file):
            return JSONResponse({"feedback": [], "total": 0})
        
        with open(feedback_file, "r") as f:
            feedback = json.load(f)
        
        return JSONResponse({"feedback": feedback, "total": len(feedback)})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/a2a/task/{task_id}/feedback/stats")
async def get_feedback_stats(task_id: str):
    """Get statistics for feedback on a task."""
    try:
        feedback_file = os.path.join(FEEDBACK_DIR, f"{task_id}.json")
        if not os.path.exists(feedback_file):
            return JSONResponse({
                "totalFeedback": 0,
                "accuracyRate": 0.0,
                "avgRating": 0.0,
                "pendingReviews": 0,
                "implementedSuggestions": 0
            })
        
        with open(feedback_file, "r") as f:
            feedback_list = json.load(f)
        
        stats = _compute_feedback_stats(feedback_list)
        return JSONResponse(stats)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/a2a/task/{task_id}/export_training")
async def export_training_data(task_id: str):
    """Export annotations + feedback as training data to both JSON and Qdrant."""
    try:
        # Get findings and annotations
        findings = await get_task_findings(task_id)
        annotations_response = await get_annotations(task_id)
        annotations = annotations_response.get("annotations", []) if isinstance(annotations_response, dict) else []
        
        # Get document text
        doc_response = await get_document(task_id)
        document_lines = doc_response.get("lines", []) if isinstance(doc_response, dict) else []
        
        # Get feedback
        feedback_response = await list_feedback(task_id)
        feedback_list = feedback_response.get("feedback", []) if isinstance(feedback_response, dict) else []
        
        # Combine into training data format
        training_entry = {
            "task_id": task_id,
            "timestamp": datetime.now().isoformat(),
            "document_lines": document_lines,
            "annotations": annotations,
            "findings": findings,
            "feedback": feedback_list
        }
        
        # Save to JSON file
        training_file = os.path.join(FEEDBACK_DIR, f"training_{task_id}.json")
        with open(training_file, "w") as f:
            json.dump(training_entry, f, indent=2)
        
        # Save to Qdrant episodic memory
        try:
            from mas_legislative.tools.memory_store import get_memory
            mem = get_memory()
            
            # Save each finding with its feedback as episodic memory
            for finding in findings:
                related_feedback = [fb for fb in feedback_list if fb.get("conflict_id") == finding.get("id")]
                
                mem.episodic.upsert(
                    record={
                        "task_id": task_id,
                        "finding": finding,
                        "feedback": related_feedback,
                        "document_snippet": document_lines[:100] if document_lines else []
                    },
                    agent="training_export",
                    rfi_metrics={"RFI": finding.get("confidence", 0.5)},
                    tags=["training", task_id, finding.get("type", "unknown")]
                )
        except Exception as mem_err:
            import sys
            sys.stderr.write(f"⚠️  Failed to save training data to Qdrant: {mem_err}\n")
        
        return JSONResponse({
            "status": "exported",
            "task_id": task_id,
            "training_file": training_file,
            "findings_count": len(findings),
            "feedback_count": len(feedback_list)
        })
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/a2a/memory/knowledge")
async def get_knowledge():
    """Get knowledge base entries from semantic memory."""
    try:
        from mas_legislative.tools.memory_store import get_memory
        mem = get_memory()
        
        # Search for all pattern types
        entries = []
        for mtype in ["pattern", "rule", "exception", "correction", "success_pattern", "failure_pattern"]:
            results = mem.semantic.search("", limit=50, mtype=mtype)
            for r in results:
                payload = r.get("payload", {})
                entries.append({
                    "id": r.get("id"),
                    "type": mtype,
                    "category": payload.get("tags", ["unknown"])[0] if payload.get("tags") else "unknown",
                    "title": payload.get("key", ""),
                    "description": str(payload.get("value", "")),
                    "confidence": payload.get("score_hint", 0.0),
                    "usage_count": 0,  # Not tracked in current schema
                    "accuracy": payload.get("score_hint", 0.0),
                    "status": "active"
                })
        
        return JSONResponse({"entries": entries, "total": len(entries)})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/a2a/memory/training")
async def get_training_data():
    """Get training examples from episodic memory."""
    try:
        from mas_legislative.tools.memory_store import get_memory
        mem = get_memory()
        
        # Get recent episodes
        results = mem.episodic.search("", limit=100)
        
        training_data = []
        for r in results:
            payload = r.get("payload", {})
            record = payload.get("record", {})
            training_data.append({
                "id": r.get("id"),
                "document_type": "Legal Analysis",
                "conflict_type": record.get("finding", {}).get("type", "unknown"),
                "original_analysis": record.get("query", ""),
                "corrected_analysis": record.get("finding", {}).get("issue", ""),
                "confidence": payload.get("rfi_metrics", {}).get("RFI", 0.0),
                "validated": True,
                "created_at": payload.get("timestamp", "")
            })
        
        return JSONResponse({"examples": training_data, "total": len(training_data)})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/a2a/memory/optimize")
async def optimize_memory():
    """Trigger memory optimization."""
    try:
        # Simple optimization: no-op for now (memory store auto-manages)
        return JSONResponse({"status": "optimized", "timestamp": datetime.now().isoformat()})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/a2a/memory/export")
async def export_memory():
    """Export knowledge base as JSON."""
    try:
        knowledge = await get_knowledge()
        training = await get_training_data()
        
        export_data = {
            "knowledge": knowledge.body.decode(),
            "training": training.body.decode(),
            "exported_at": datetime.now().isoformat()
        }
        
        return JSONResponse(export_data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/a2a/memory/import")
async def import_memory(request: Request):
    """Import knowledge base from JSON."""
    try:
        # Placeholder: accept JSON but don't overwrite existing memory
        body = await request.json()
        return JSONResponse({"status": "imported", "timestamp": datetime.now().isoformat()})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/a2a/task/{task_id}/cancel")
async def cancel_analysis(task_id: str):
    """Cancel a running task."""
    try:
        result = await cancel_task(task_id)
        return JSONResponse(result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ===== HELPER FUNCTIONS =====

def _compute_feedback_stats(feedback_list: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute statistics from feedback list."""
    total = len(feedback_list)
    if total == 0:
        return {
            "totalFeedback": 0,
            "accuracyRate": 0.0,
            "avgRating": 0.0,
            "pendingReviews": 0,
            "implementedSuggestions": 0
        }
    
    correct = sum(1 for f in feedback_list if f.get("is_correct") is True)
    avg_rating = sum(f.get("rating", 0) for f in feedback_list) / total
    pending = sum(1 for f in feedback_list if f.get("status") == "pending")
    implemented = sum(1 for f in feedback_list if f.get("status") == "implemented")
    
    return {
        "totalFeedback": total,
        "accuracyRate": round((correct / total) * 100, 1),
        "avgRating": round(avg_rating, 1),
        "pendingReviews": pending,
        "implementedSuggestions": implemented
    }


def _compute_kpis(findings: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute KPIs from findings with severity-based scoring."""
    conflicts = sum(1 for f in findings if f.get("type") == "collision" or f.get("collision_data"))
    quality_issues = sum(1 for f in findings if f.get("type") == "gap")
    
    # Count by severity for better scoring
    critical = sum(1 for f in findings if str(f.get("severity", "")).lower() == "critical")
    high = sum(1 for f in findings if str(f.get("severity", "")).lower() == "high")
    medium = sum(1 for f in findings if str(f.get("severity", "")).lower() == "medium")
    low = sum(1 for f in findings if str(f.get("severity", "")).lower() == "low")
    
    # More realistic scoring algorithm based on severity
    score = max(0, 100 - (critical * 20) - (high * 15) - (medium * 10) - (low * 5))
    
    return {
        "conflicts": conflicts,
        "qualityIssues": quality_issues,
        "score": int(score)
    }


def _extract_agent_statuses(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Extract agent statuses from log messages."""
    agents = {
        "ADVANCEDHARMONIZATIONAGENT": {"id": "harmonization-agent", "name": "Harmonization Agent", "status": "idle", "progress": 0},
        "ADVANCEDCOLLISIONDETECTOR": {"id": "collision-detector", "name": "Collision Detector", "status": "idle", "progress": 0},
        "CONSTITUTIONEUVERIFIER": {"id": "constitution-eu-verifier", "name": "Constitution/EU Verifier", "status": "idle", "progress": 0},
        "FUNDAMENTALRIGHTSAGENT": {"id": "fundamental-rights-agent", "name": "Fundamental Rights", "status": "idle", "progress": 0},
        "COMPETENCEAGENT": {"id": "competence-agent", "name": "Competence Agent", "status": "idle", "progress": 0},
        "ADVANCEDDELEGATIONCHECKER": {"id": "delegation-checker", "name": "Delegation (Art. 80 GG)", "status": "idle", "progress": 0},
        "ADVANCEDTEMPORALLOGICAGENT": {"id": "temporal-logic-agent", "name": "Temporal Logic", "status": "idle", "progress": 0},
        "ADVANCEDSTRUCTUREAGENT": {"id": "structure-agent", "name": "Structure Agent", "status": "idle", "progress": 0},
        "ADVANCEDLANGUAGEREVIEWER": {"id": "language-reviewer", "name": "Language Reviewer", "status": "idle", "progress": 0},
    }
    
    # Parse messages for agent activity
    for msg in messages:
        text = msg.get("text", "").upper().replace(" ", "").replace("_", "")
        for agent_key, agent_info in agents.items():
            if agent_key in text:
                if "START" in text or "RUNNING" in text:
                    agent_info["status"] = "running"
                    agent_info["progress"] = 50
                elif "COMPLETE" in text or "OUTPUT" in text:
                    agent_info["status"] = "completed"
                    agent_info["progress"] = 100
    
    return list(agents.values())


def _findings_to_conflicts(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert findings to conflict objects for UI."""
    conflicts = []
    
    for idx, f in enumerate(findings):
        if f.get("type") != "collision" and not f.get("collision_data"):
            continue
        
        # Map severity
        severity_map = {"critical": "critical", "high": "high", "medium": "medium", "low": "low", "info": "low"}
        severity = severity_map.get(f.get("severity", "low"), "low")
        
        # Determine category
        collision_data = f.get("collision_data", {})
        ctype = collision_data.get("collision_type", f.get("collision_type", "unknown"))
        category_map = {"vertical": "contradiction", "horizontal": "inconsistency", "cross_system": "overlap"}
        category = category_map.get(ctype, "contradiction")
        
        details = f.get("details", {})
        
        conflict = {
            "id": f"conf-{idx:03d}",
            "title": f.get("issue", "Unbekannter Konflikt")[:100],
            "description": details.get("detailed_analysis", f.get("issue", ""))[:500],
            "severity": severity,
            "category": category,
            "status": "unresolved",
            "location": {
                "section": ", ".join(f.get("citations", [])[:2]),
                "paragraph": 0,
                "line": 0
            },
            "conflictingElements": f.get("citations", [])[:3],
            "recommendation": collision_data.get("resolution_strategy", f.get("remedy", ""))[:200],
            "detectedAt": datetime.now().isoformat(),
            "confidence": int((f.get("confidence", 0.5) or 0.5) * 100)
        }
        
        conflicts.append(conflict)
    
    return conflicts


def _extract_sections(text: str) -> List[Dict[str, Any]]:
    """Extract document sections heuristically."""
    import re
    sections = []
    lines = text.split("\n")
    
    # Find section headers (e.g., "SECTION X:", "§ X", "Art. X")
    for idx, line in enumerate(lines):
        if re.match(r"^(SECTION|ABSCHNITT|§|Art\.)\s+\d+", line, re.IGNORECASE):
            sections.append({
                "id": f"sec-{len(sections)+1}",
                "title": line.strip()[:50],
                "startLine": idx + 1,
                "endLine": idx + 20,  # Approximate
                "level": 1
            })
    
    return sections


def _findings_to_annotations(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert findings to annotations for document viewer."""
    annotations = []
    
    for idx, f in enumerate(findings):
        details = f.get("details", {})
        
        # Extract anchors/line numbers from justification_spans or anchors
        spans = details.get("justification_spans", [])
        anchors = details.get("anchors", [])
        
        # Create annotation for first anchor
        if anchors:
            annotation = {
                "id": f"ann-{idx:03d}",
                "type": "conflict" if f.get("type") == "collision" else "quality",
                "startLine": 1,  # Would need line mapping from PDF
                "endLine": 1,
                "startChar": 0,
                "endChar": len(anchors[0]) if anchors else 10,
                "text": anchors[0] if anchors else "",
                "comment": f.get("issue", "")[:200],
                "severity": f.get("severity", "low"),
                "conflictId": f"conf-{idx:03d}"
            }
            annotations.append(annotation)
    
    return annotations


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


@app.get("/a2a/history")
async def list_history(limit: int = Query(100, ge=1, le=500), status: Optional[str] = Query(None)):
    store = HistoryStore.instance()
    runs = store.list(limit=limit, status=status)
    return JSONResponse({"analyses": runs})


@app.get("/a2a/history/{task_id}")
async def get_history_task(task_id: str):
    store = HistoryStore.instance()
    record = store.get(task_id)
    if not record:
        raise HTTPException(status_code=404, detail="History entry not found")
    return JSONResponse(record)


@app.post("/a2a/history/{task_id}/rerun")
async def rerun_history_task(task_id: str):
    store = HistoryStore.instance()
    record = store.get(task_id)
    if not record:
        raise HTTPException(status_code=404, detail="History entry not found")

    params = record.get("metadata", {}).get("params", {})
    pdf_path = record.get("pdf_path")

    if not pdf_path or not os.path.exists(pdf_path):
        raise HTTPException(status_code=400, detail="Original PDF path no longer available")

    payload = {
        "pdf_path": pdf_path,
        "prompt": params.get("prompt"),
        "flags": params.get("flags", {}),
        "selected_agents": params.get("selected_agents"),
    }

    result = await start_task(payload)
    return JSONResponse(result)



import asyncio
import json
import os
import shlex
import subprocess
import threading
import uuid
import signal
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Deque, Dict, List, Optional

from .history_store import HistoryStore



LOG_WARNING_THRESHOLD = 400  # aggregated log messages per window before we signal pressure
LOG_WINDOW_SECONDS = 60
LOG_BATCH_SIZE = 35  # lines to accumulate before emitting a batched event
LOG_FLUSH_INTERVAL_SECONDS = 0.5  # flush pending buffer at least twice per second


@dataclass
class TaskState:
    task_id: str
    status: str = "queued"  # queued|running|succeeded|failed
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    params: Dict[str, Any] = field(default_factory=dict)
    messages: List[Dict[str, Any]] = field(default_factory=list)
    artifacts: Dict[str, str] = field(default_factory=dict)  # artifact_id -> path
    return_code: Optional[int] = None
    process: Optional[asyncio.subprocess.Process] = None
    findings: List[Dict[str, Any]] = field(default_factory=list)  # Cached findings
    runner_task: Optional[asyncio.Task] = None  # Keep reference to prevent GC
    log_window_start: datetime = field(default_factory=lambda: datetime.now())
    log_event_count: int = 0
    log_warning_emitted: bool = False
    log_buffer: List[str] = field(default_factory=list)
    log_buffer_last_flush: datetime = field(default_factory=lambda: datetime.now())
    event_sequence: int = 0
    event_buffer: Deque[Dict[str, Any]] = field(default_factory=lambda: deque(maxlen=200))


_TASKS: Dict[str, TaskState] = {}
_EVENT_QUEUES: Dict[str, asyncio.Queue] = {}


def _make_task_id() -> str:
    return "tsk_" + uuid.uuid4().hex[:12]


def get_event_queue(task_id: str) -> Optional[asyncio.Queue]:
    return _EVENT_QUEUES.get(task_id)


async def _queue_event(state: TaskState, queue: asyncio.Queue, payload: Dict[str, Any]) -> None:
    """Attach incremental event id, persist payload, and push to queue."""
    state.event_sequence += 1
    event = dict(payload)
    event.setdefault("ts", datetime.now().isoformat())
    event["event_id"] = state.event_sequence
    state.event_buffer.append(event)
    await queue.put(event)


def get_task_event_buffer(task_id: str, after_id: Optional[int] = None) -> List[Dict[str, Any]]:
    state = _TASKS.get(task_id)
    if not state:
        return []
    if after_id is None:
        return list(state.event_buffer)
    return [evt for evt in state.event_buffer if evt.get("event_id", 0) > after_id]


async def start_task(params: Dict[str, Any]) -> Dict[str, Any]:
    """Start a MAS run using the existing CLI contract in a subprocess.

    params may contain: pdf_path, prompt, output, flags{ pdf(bool), audit(str), eval(bool), eval_pdf, eval_csv }
    """
    # DEBUG: Log that start_task was called
    try:
        debug_file = os.path.join(os.path.dirname(__file__), "..", "..", "reports", "bridge_debug.log")
        os.makedirs(os.path.dirname(debug_file), exist_ok=True)
        with open(debug_file, "a") as f:
            f.write(f"[{datetime.now().isoformat()}] 📥 start_task called with params: {params.keys()}\n")
    except Exception:
        pass
    
    task_id = _make_task_id()
    state = TaskState(task_id=task_id, params=params)
    _TASKS[task_id] = state
    q: asyncio.Queue = asyncio.Queue()
    _EVENT_QUEUES[task_id] = q
    
    # Register input PDF as artifact
    pdf_path = params.get("pdf_path")
    if pdf_path and os.path.exists(pdf_path):
        state.artifacts["pdf_input"] = os.path.abspath(pdf_path)
    
    # DEBUG: Log task created
    try:
        debug_file = os.path.join(os.path.dirname(__file__), "..", "..", "reports", "bridge_debug.log")
        with open(debug_file, "a") as f:
            f.write(f"[{datetime.now().isoformat()}] ✅ Task {task_id} created, about to start _runner\n")
    except Exception:
        pass

    async def _runner():
        # CRITICAL DEBUG: Create a marker file to prove _runner() was called
        try:
            with open(f"/tmp/runner_started_{task_id}.txt", "w") as f:
                f.write(f"Runner started at {datetime.now().isoformat()}\n")
        except:
            pass
        
        # DEBUG: Log that _runner started - with detailed error handling
        try:
            debug_file = os.path.join(os.path.dirname(__file__), "..", "..", "reports", "bridge_debug.log")
            with open(debug_file, "a") as f:
                f.write(f"[{datetime.now().isoformat()}] 🏃 _runner() STARTED for task {task_id}\n")
                f.flush()
        except Exception as e:
            # If logging fails, try to write error to a different file
            try:
                with open("/tmp/bridge_error.log", "a") as f:
                    f.write(f"[{datetime.now().isoformat()}] ERROR in _runner logging: {e}\n")
            except:
                pass
        
        try:
            state.status = "running"
            state.started_at = datetime.now().isoformat()
            task_started_data = {"task_id": task_id}
            if params.get("selected_agents"):
                task_started_data["selected_agents"] = params["selected_agents"]
            await _queue_event(state, q, {"type": "task_started", "data": task_started_data, "ts": state.started_at})
            
            # Check Qdrant availability and warn frontend if needed
            try:
                from mas_legislative.tools.memory_store import get_memory
                mem = get_memory()
                if not mem._qdrant_available:
                    await _queue_event(state, q, {
                        "type": "warning",
                        "data": {
                            "title": "Semantic Memory nicht verfügbar",
                            "message": "Qdrant läuft nicht. Analyse funktioniert eingeschränkt ohne Semantic Memory. Starte Docker und Qdrant für volle Funktionalität.",
                            "action": "Siehe QUICK_FIX_FINAL.md für Anleitung"
                        }
                    })
            except Exception as e:
                # Silently fail - don't crash analysis if memory check fails
                import sys
                sys.stderr.write(f"⚠️ Memory check failed: {e}\n")

            cmd = _build_cli_command(params)
            await _queue_event(state, q, {"type": "command", "cmd": cmd})
            
            # DEBUG: Print command to stderr AND debug file for visibility
            import sys
            debug_msg = f"\n{'='*80}\n🚀 STARTING ANALYSIS: {task_id}\n📝 COMMAND: {cmd}\n{'='*80}\n\n"
            sys.stderr.write(debug_msg)
            sys.stderr.flush()
            
            # Also write to debug file
            try:
                debug_file = os.path.join(os.path.dirname(__file__), "..", "..", "reports", "bridge_debug.log")
                os.makedirs(os.path.dirname(debug_file), exist_ok=True)
                with open(debug_file, "a") as f:
                    f.write(f"[{datetime.now().isoformat()}] {debug_msg}")
            except Exception:
                pass
        except Exception as e:
            import sys
            sys.stderr.write(f"❌ ERROR in _runner setup: {e}\n")
            sys.stderr.flush()
            state.status = "failed"
            state.finished_at = datetime.now().isoformat()
            await _queue_event(state, q, {"type": "error", "data": {"error": str(e)}, "ts": state.finished_at})
            await q.put("__A2A_EOF__")
            return
        
        try:
            env = os.environ.copy()
            env.setdefault("PYTHONUNBUFFERED", "1")
            
            # Auto-approve budget for web UI (no interactive terminal available)
            env["BUDGET_AUTO_APPROVE"] = "1"
            env["INTERACTIVE_BUDGET_PROMPT"] = "0"
            
            import sys
            sys.stderr.write(f"⏳ Creating subprocess...\n")
            sys.stderr.flush()
            
            # Write to debug file
            try:
                debug_file = os.path.join(os.path.dirname(__file__), "..", "..", "reports", "bridge_debug.log")
                with open(debug_file, "a") as f:
                    f.write(f"[{datetime.now().isoformat()}] ⏳ Creating subprocess...\n")
            except Exception:
                pass
            
            proc = await asyncio.create_subprocess_shell(
                cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                env=env,
            )
            state.process = proc
            
            # DEBUG: Confirm process started
            success_msg = f"✅ Process started with PID: {proc.pid}\n\n"
            sys.stderr.write(success_msg)
            sys.stderr.flush()
            
            # Write to debug file
            try:
                debug_file = os.path.join(os.path.dirname(__file__), "..", "..", "reports", "bridge_debug.log")
                with open(debug_file, "a") as f:
                    f.write(f"[{datetime.now().isoformat()}] {success_msg}")
            except Exception:
                pass
        except Exception as e:
            import sys
            sys.stderr.write(f"❌ ERROR starting subprocess: {e}\n")
            sys.stderr.write(f"   Command was: {cmd}\n")
            sys.stderr.flush()
            state.status = "failed"
            state.finished_at = datetime.now().isoformat()
            await _queue_event(state, q, {"type": "error", "data": {"error": f"Failed to start subprocess: {e}"}, "ts": state.finished_at})
            await q.put("__A2A_EOF__")
            return

        # Heartbeat task
        async def _heartbeat():
            interval = 8
            while state.status == "running":
                try:
                    await _queue_event(state, q, {"type": "heartbeat"})
                except Exception:
                    # Heartbeat should never crash the runner; swallow transient queue errors
                    pass
                await asyncio.sleep(interval)

        heartbeat_task = asyncio.create_task(_heartbeat())

        async def _flush_log_buffer(now: Optional[datetime] = None, *, force: bool = False) -> None:
            if not state.log_buffer:
                return
            now = now or datetime.now()
            if not force:
                if (
                    len(state.log_buffer) < LOG_BATCH_SIZE
                    and (now - state.log_buffer_last_flush).total_seconds() < LOG_FLUSH_INTERVAL_SECONDS
                ):
                    return
            combined = "\n".join(state.log_buffer)
            msg = {
                "type": "log",
                "text": combined,
                "ts": now.isoformat(),
                "batched": True,
                "count": len(state.log_buffer),
            }
            state.messages.append(msg)
            await _queue_event(state, q, msg)
            state.log_buffer.clear()
            state.log_buffer_last_flush = now

        assert proc.stdout is not None
        async for line in proc.stdout:
            text = line.decode(errors="ignore").rstrip("\n")
            
            # ✅ PRINT RAW LOG TO TERMINAL (with ANSI colors preserved)
            # Use stderr for immediate output (not buffered)
            import sys
            sys.stderr.write(text + "\n")
            sys.stderr.flush()
            
            # ✅ ALSO write to dedicated analysis log file for background mode
            try:
                log_dir = os.path.join(os.path.dirname(__file__), "..", "..", "reports")
                os.makedirs(log_dir, exist_ok=True)
                log_file = os.path.join(log_dir, f"analysis_{task_id}.log")
                with open(log_file, "a", encoding="utf-8") as f:
                    f.write(text + "\n")
            except Exception:
                pass  # Don't fail if logging fails
            
            # Emit structured events for UI
            structured_event = _parse_log_line_to_event(text, task_id)
            if structured_event:
                await _queue_event(state, q, structured_event)
            else:
                if "User agent selection applied" in text:
                    try:
                        import json as _json
                        if "effective_sequence" in text:
                            start = text.find("{")
                            end = text.rfind("}")
                            if start != -1 and end != -1:
                                payload = _json.loads(text[start:end+1])
                                seq = payload.get("effective_sequence")
                                if isinstance(seq, list):
                                    await _queue_event(state, q, {
                                        "type": "sequence",
                                        "data": {"sequence": seq},
                                    })
                    except Exception:
                        pass
            
            # Buffer raw logs (strip ANSI codes) to throttle SSE chatter
            clean_text = _strip_ansi_codes(text)
            state.log_buffer.append(clean_text)
            now = datetime.now()
            flush_due_to_size = len(state.log_buffer) >= LOG_BATCH_SIZE
            flush_due_to_time = (now - state.log_buffer_last_flush).total_seconds() >= LOG_FLUSH_INTERVAL_SECONDS
            if flush_due_to_size or flush_due_to_time:
                await _flush_log_buffer(now)
            
            # artifact hints
            _detect_artifacts_from_line(state, text)
            
            # Parse findings from log if present
            _parse_findings_from_line(state, text)
            
            # Monitor log emission volume per analysis window and surface warnings once per window
            now = datetime.now()
            if (now - state.log_window_start) > timedelta(seconds=LOG_WINDOW_SECONDS):
                state.log_window_start = now
                state.log_event_count = 0
                state.log_warning_emitted = False

            if state.log_buffer:
                state.log_event_count += len(state.log_buffer)
                if (
                    state.log_event_count >= LOG_WARNING_THRESHOLD
                    and not state.log_warning_emitted
                ):
                    await _flush_log_buffer(now, force=True)
                    state.log_warning_emitted = True
                    warning_payload = {
                        "type": "warning",
                        "data": {
                            "title": "Hohe Log-Auslastung",
                            "message": (
                                "Die Analyse erzeugt sehr viele Log-Nachrichten. "
                                "Erwägen Sie eine Drosselung oder Bündelung, um die Echtzeit-Verbindung stabil zu halten."
                            ),
                            "category": "log_pressure",
                        },
                    }
                    await _queue_event(state, q, warning_payload)

            # Emit KPI updates during analysis (every 50 findings)
            if len(state.findings) % 50 == 0 and len(state.findings) > 0:
                kpis = _compute_final_kpis(state.findings)
                await _queue_event(state, q, {"type": "kpi_update", "data": kpis})

        # After loop completes (all output consumed)
        await _flush_log_buffer(force=True)
        rc = await proc.wait()
        heartbeat_task.cancel()

        state.return_code = rc
        state.finished_at = datetime.now().isoformat()
        state.status = "succeeded" if rc == 0 else "failed"

        # Final KPI update with all metrics
        kpis = _compute_final_kpis(state.findings)
        await _queue_event(state, q, {"type": "kpi_update", "data": kpis, "ts": state.finished_at})
        
        # Emit completion event with full state
        completion_data = {
            "success": rc == 0,
            "kpis": kpis,
            "status": state.status,
            "findings_count": len(state.findings),
            "artifacts_count": len(state.artifacts),
            "duration_seconds": (datetime.fromisoformat(state.finished_at) - datetime.fromisoformat(state.started_at or state.created_at)).total_seconds() if state.started_at else 0,
        }
        await _queue_event(state, q, {"type": "completed", "data": completion_data, "ts": state.finished_at})

        try:
            HistoryStore.instance().record_run(
                task_id=task_id,
                state=state,
                params=params,
                kpis=kpis,
                completion=completion_data,
            )
        except Exception as history_err:
            import sys
            sys.stderr.write(f"⚠️  Failed to persist history for {task_id}: {history_err}\n")

        # Send artifacts list
        if state.artifacts:
            await _queue_event(state, q, {"type": "artifacts_ready", "data": {"artifacts": list(state.artifacts.keys())}, "ts": state.finished_at})
        
        await q.put("__A2A_EOF__")

    # DEBUG: Log before creating task
    try:
        debug_file = os.path.join(os.path.dirname(__file__), "..", "..", "reports", "bridge_debug.log")
        with open(debug_file, "a") as f:
            f.write(f"[{datetime.now().isoformat()}] 🔄 Creating asyncio task for _runner\n")
            # Check if event loop is running
            try:
                loop = asyncio.get_running_loop()
                f.write(f"[{datetime.now().isoformat()}] ✅ Event loop found: {loop}\n")
            except RuntimeError as e:
                f.write(f"[{datetime.now().isoformat()}] ❌ NO EVENT LOOP: {e}\n")
    except Exception as e:
        try:
            with open("/tmp/bridge_error.log", "a") as f:
                f.write(f"[{datetime.now().isoformat()}] ERROR before create_task: {e}\n")
        except:
            pass
    
    # CRITICAL FIX: Store task reference to prevent garbage collection
    try:
        task = asyncio.create_task(_runner())
        # Store task in state to keep it alive
        state.runner_task = task
        
        # DEBUG: Log after creating task
        try:
            debug_file = os.path.join(os.path.dirname(__file__), "..", "..", "reports", "bridge_debug.log")
            with open(debug_file, "a") as f:
                f.write(f"[{datetime.now().isoformat()}] ✅ Asyncio task created (id={id(task)}), returning response\n")
        except Exception:
            pass
    except Exception as e:
        try:
            debug_file = os.path.join(os.path.dirname(__file__), "..", "..", "reports", "bridge_debug.log")
            with open(debug_file, "a") as f:
                f.write(f"[{datetime.now().isoformat()}] ❌ ERROR creating task: {e}\n")
        except:
            pass
        try:
            with open("/tmp/bridge_error.log", "a") as f:
                f.write(f"[{datetime.now().isoformat()}] ERROR creating task: {e}\n")
        except:
            pass
    
    return {"task_id": task_id, "status": state.status, "created_at": state.created_at}


def _build_cli_command(params: Dict[str, Any]) -> str:
    """Build a CLI command that runs under the intended conda env (default: 'mat').

    Priority:
    1) MAT_PYTHON absolute path
    2) Auto-detect conda env python
    3) conda run -n MAT_CONDA_ENV python
    4) fallback: python3 (best-effort)
    """
    env_python = os.getenv("MAT_PYTHON", "").strip()
    conda_env = os.getenv("MAT_CONDA_ENV", "mat").strip()
    
    if env_python and os.path.exists(env_python):
        py = shlex.quote(env_python)
    else:
        # Try to auto-detect conda env python path
        try:
            import subprocess as sp
            result = sp.run(
                ["conda", "env", "list", "--json"],
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode == 0:
                import json as _json
                envs = _json.loads(result.stdout).get("envs", [])
                for env_path in envs:
                    if env_path.endswith(f"/envs/{conda_env}") or env_path.endswith(f"/{conda_env}"):
                        python_path = os.path.join(env_path, "bin", "python")
                        if os.path.exists(python_path):
                            py = shlex.quote(python_path)
                            break
                else:
                    # Fallback to conda run if path not found
                    py = f"conda run -n {shlex.quote(conda_env)} python"
            else:
                py = f"conda run -n {shlex.quote(conda_env)} python"
        except Exception:
            # If auto-detection fails, use conda run
            py = f"conda run -n {shlex.quote(conda_env)} python"
    
    module = "-u -m mas_legislative.main"

    # Assemble command as a string (since 'py' may be a compound command)
    cmd_parts: List[str] = [py, module]
    pdf_path = params.get("pdf_path")
    prompt = params.get("prompt")
    output = params.get("output")
    flags = params.get("flags", {}) or {}
    selected_agents = params.get("selected_agents") or []
    if pdf_path:
        cmd_parts.append(shlex.quote(str(pdf_path)))
    if prompt:
        cmd_parts.extend(["--prompt", shlex.quote(str(prompt))])
    if output:
        cmd_parts.extend(["-o", shlex.quote(str(output))])
    if isinstance(flags.get("pdf"), bool) and flags.get("pdf"):
        cmd_parts.append("--pdf")
    audit = flags.get("audit")
    if isinstance(audit, str) and audit in {"none", "light", "full"}:
        cmd_parts.extend(["--audit", audit])
    # Add mode parameter if specified
    mode = flags.get("mode")
    if isinstance(mode, str) and mode in {"standard", "detailed", "intelligent"}:
        cmd_parts.extend(["--mode", mode])
    if flags.get("eval"):
        cmd_parts.append("--eval")
        if flags.get("eval_pdf"):
            cmd_parts.extend(["--eval-pdf", shlex.quote(str(flags.get("eval_pdf")))])
        if flags.get("eval_csv"):
            cmd_parts.extend(["--eval-csv", shlex.quote(str(flags.get("eval_csv")))])
    if isinstance(selected_agents, list) and selected_agents:
        joined = ",".join(str(agent) for agent in selected_agents if agent)
        if joined:
            cmd_parts.extend(["--agent-list", shlex.quote(joined)])
    return " ".join(cmd_parts)


def _detect_artifacts_from_line(state: TaskState, line: str) -> None:
    # Heuristics: capture report path, pdf path, audit jsonl, csv appended
    line_l = line.lower()
    def _add(art_id: str, path: str) -> None:
        if path and os.path.exists(path):
            state.artifacts[art_id] = os.path.abspath(path)

    # Simple patterns
    if "report" in line_l and (".md" in line_l or ".pdf" in line_l):
        for token in line.split():
            if token.endswith(".md"):
                _add("report_md", token)
            if token.endswith(".pdf"):
                _add("report_pdf", token)
    if "audit" in line_l and line_l.endswith(".jsonl"):
        for token in line.split():
            if token.endswith(".jsonl"):
                _add("audit_jsonl", token)
    if ".csv" in line_l and ("eval" in line_l or "lcgs" in line_l):
        for token in line.split():
            if token.endswith(".csv"):
                _add("eval_csv", token)


async def get_task_state(task_id: str) -> Dict[str, Any]:
    st = _TASKS.get(task_id)
    if not st:
        raise ValueError("unknown task")
    return {
        "task_id": st.task_id,
        "status": st.status,
        "created_at": st.created_at,
        "started_at": st.started_at,
        "finished_at": st.finished_at,
        "params": st.params,
        "artifacts": list(st.artifacts.keys()),
        "return_code": st.return_code,
    }


async def list_messages(task_id: str, since: Optional[str] = None) -> Dict[str, Any]:
    st = _TASKS.get(task_id)
    if not st:
        raise ValueError("unknown task")
    msgs = st.messages
    if since:
        msgs = [m for m in msgs if m.get("ts", "") > since]
    return {"task_id": task_id, "messages": msgs}


async def list_artifacts(task_id: str) -> Dict[str, Any]:
    st = _TASKS.get(task_id)
    if not st:
        raise ValueError("unknown task")
    items = []
    for aid, path in st.artifacts.items():
        items.append({"artifact_id": aid, "path": path, "exists": os.path.exists(path)})
    return {"task_id": task_id, "artifacts": items}


async def get_artifact_path(task_id: str, artifact_id: str) -> str:
    st = _TASKS.get(task_id)
    if not st:
        raise ValueError("unknown task")
    path = st.artifacts.get(artifact_id)
    if not path:
        raise ValueError("artifact not found")
    return path


async def get_task_findings(task_id: str) -> List[Dict[str, Any]]:
    """Get cached findings for a task."""
    st = _TASKS.get(task_id)
    if not st:
        raise ValueError("unknown task")
    
    # Return cached findings if available
    if st.findings:
        return st.findings
    
    # Otherwise try to load from audit JSONL
    audit_path = st.artifacts.get("audit_jsonl")
    if audit_path and os.path.exists(audit_path):
        findings = []
        with open(audit_path, "r") as f:
            for line in f:
                try:
                    record = json.loads(line)
                    if record.get("finding"):
                        findings.append(record["finding"])
                except Exception:
                    continue
        st.findings = findings
        return findings
    
    return []


async def get_task_pdf_path(task_id: str) -> Optional[str]:
    """Get PDF path for a task."""
    st = _TASKS.get(task_id)
    if not st:
        raise ValueError("unknown task")
    return st.params.get("pdf_path")


async def cancel_task(task_id: str) -> Dict[str, Any]:
    """Cancel a running task by terminating its subprocess."""
    st = _TASKS.get(task_id)
    if not st:
        raise ValueError("unknown task")
    
    if st.status != "running":
        return {"status": "not_running", "task_id": task_id}
    
    # Try to terminate the process
    if st.process:
        try:
            st.process.terminate()
            await asyncio.sleep(1)
            if st.process.returncode is None:
                st.process.kill()
            st.status = "cancelled"
            st.finished_at = datetime.now().isoformat()
        except Exception:
            pass
    
    return {"status": "cancelled", "task_id": task_id}


def _strip_ansi_codes(text: str) -> str:
    """Remove ANSI escape codes from text."""
    import re
    ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
    return ansi_escape.sub('', text)

def _parse_log_line_to_event(line: str, task_id: str) -> Optional[Dict[str, Any]]:
    """Parse log line and emit structured events for UI."""
    import re
    
    # Detect explicit progress percentages (workflow progress)
    if "Progress" in line:
        percent_match = re.search(r"Progress:\s.*?([0-9]+(?:\.[0-9]+)?)%", line)
        if percent_match:
            try:
                percent = float(percent_match.group(1))
                return {
                    "type": "workflow_progress",
                    "data": {"percent": percent},
                    "ts": datetime.now().isoformat(),
                }
            except ValueError:
                pass

    # Strip ANSI escape codes first
    line = _strip_ansi_codes(line)
    
    # Detect workflow step marker (e.g., "Step 1/4")
    step_match = re.search(r"STEP\s*(\d+)\s*/\s*(\d+)", line.upper())
    if step_match:
        try:
            current = int(step_match.group(1))
            total = int(step_match.group(2))
            total = total if total > 0 else 1
            return {
                "type": "workflow_step",
                "data": {"current": current, "total": total},
                "ts": datetime.now().isoformat(),
            }
        except ValueError:
            pass

    # Map actual backend agents to frontend IDs
    agent_patterns = {
        "ADVANCEDHARMONIZATIONAGENT": "harmonization-agent",
        "HARMONIZATIONAGENT": "harmonization-agent",
        "ADVANCEDCOLLISIONDETECTOR": "collision-detector",
        "COLLISIONDETECTOR": "collision-detector",
        "CONSTITUTIONEUVERIFIER": "constitution-eu-verifier",
        "FUNDAMENTALRIGHTSAGENT": "fundamental-rights-agent",
        "COMPETENCEAGENT": "competence-agent",
        "ADVANCEDDELEGATIONCHECKER": "delegation-checker",
        "DELEGATIONCHECKER": "delegation-checker",
        "ADVANCEDTEMPORALLOGICAGENT": "temporal-logic-agent",
        "TEMPORALLOGICAGENT": "temporal-logic-agent",
        "ADVANCEDSTRUCTUREAGENT": "structure-agent",
        "STRUCTUREAGENT": "structure-agent",
        "ADVANCEDLANGUAGEREVIEWER": "language-reviewer",
        "LANGUAGEREVIEWER": "language-reviewer",
        # Legacy names for compatibility
        "COLLISION_DETECTOR": "collision-detector",
        "CONSTITUTION_EU_VERIFIER": "constitution-eu-verifier",
        "DELEGATION_CHECKER": "delegation-checker",
        "TEMPORAL_AGENT": "temporal-logic-agent",
        "STRUCTURE_AGENT": "structure-agent",
        "LANGUAGE_REVIEWER": "language-reviewer",
    }

    agent_display_names = {
        "harmonization-agent": "Harmonization Agent",
        "collision-detector": "Collision Detector",
        "constitution-eu-verifier": "Constitution/EU Verifier",
        "fundamental-rights-agent": "Fundamental Rights",
        "competence-agent": "Competence Agent",
        "delegation-checker": "Delegation (Art. 80 GG)",
        "temporal-logic-agent": "Temporal Logic",
        "structure-agent": "Structure Agent",
        "language-reviewer": "Language Reviewer",
    }
    
    # Normalize line for pattern matching (remove spaces, underscores, special chars)
    line_upper = line.upper().replace(" ", "").replace("_", "").replace("-", "")
    
    # Check for agent mentions in the log line
    for agent_key, agent_id in agent_patterns.items():
        agent_key_normalized = agent_key.replace("_", "").replace("-", "")
        if agent_key_normalized in line_upper:
            # Look for "Starting" pattern (agent start)
            if "STARTING" in line_upper or ("START" in line_upper and "ING" in line_upper):
                return {
                    "type": "agent_status",
                    "data": {
                        "agent": agent_id,
                        "id": agent_id,
                        "name": agent_display_names.get(agent_id, agent_id),
                        "status": "running",
                        "progress": 10,
                    },
                    "ts": datetime.now().isoformat(),
                }
            # Look for "Progress" pattern (agent in progress)
            elif "PROGRESS" in line_upper:
                return {
                    "type": "agent_status",
                    "data": {
                        "agent": agent_id,
                        "id": agent_id,
                        "name": agent_display_names.get(agent_id, agent_id),
                        "status": "running",
                        "progress": 50,
                    },
                    "ts": datetime.now().isoformat(),
                }
            # Look for "Completed" pattern (agent complete)
            elif "COMPLETED" in line_upper or "OUTPUT" in line_upper:
                return {
                    "type": "agent_status",
                    "data": {
                        "agent": agent_id,
                        "id": agent_id,
                        "name": agent_display_names.get(agent_id, agent_id),
                        "status": "completed",
                        "progress": 100,
                    },
                    "ts": datetime.now().isoformat(),
                }
    
    # Don't treat "reasons" debug output as error
    if ("ERROR" in line.upper() or "FAILED" in line.upper()) and "reasons" not in line.lower():
        return {
            "type": "error",
            "data": {"message": line[:200]},
            "ts": datetime.now().isoformat()
        }
    
    return None


def _parse_findings_from_line(state: TaskState, line: str) -> None:
    """Parse findings from log line if JSON structure detected."""
    try:
        # Look for JSON-like structures in log
        if line.strip().startswith("{") and "issue" in line and "confidence" in line:
            finding = json.loads(line)
            state.findings.append(finding)
    except Exception:
        pass


def _compute_final_kpis(findings: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute final KPIs from findings with severity-based scoring."""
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



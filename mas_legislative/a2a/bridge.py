import asyncio
import json
import os
import shlex
import subprocess
import threading
import uuid
import signal
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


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


_TASKS: Dict[str, TaskState] = {}
_EVENT_QUEUES: Dict[str, asyncio.Queue] = {}


def _make_task_id() -> str:
    return "tsk_" + uuid.uuid4().hex[:12]


def get_event_queue(task_id: str) -> Optional[asyncio.Queue]:
    return _EVENT_QUEUES.get(task_id)


async def start_task(params: Dict[str, Any]) -> Dict[str, Any]:
    """Start a MAS run using the existing CLI contract in a subprocess.

    params may contain: pdf_path, prompt, output, flags{ pdf(bool), audit(str), eval(bool), eval_pdf, eval_csv }
    """
    task_id = _make_task_id()
    state = TaskState(task_id=task_id, params=params)
    _TASKS[task_id] = state
    q: asyncio.Queue = asyncio.Queue()
    _EVENT_QUEUES[task_id] = q

    async def _runner():
        state.status = "running"
        state.started_at = datetime.now().isoformat()
        await q.put({"type": "task_started", "data": {"task_id": task_id}, "ts": state.started_at})

        cmd = _build_cli_command(params)
        await q.put({"type": "command", "cmd": cmd, "ts": datetime.now().isoformat()})
        env = os.environ.copy()
        env.setdefault("PYTHONUNBUFFERED", "1")
        
        # Auto-approve budget for web UI (no interactive terminal available)
        env["BUDGET_AUTO_APPROVE"] = "1"
        env["INTERACTIVE_BUDGET_PROMPT"] = "0"
        
        proc = await asyncio.create_subprocess_shell(
            cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=env,
        )
        state.process = proc

        # Heartbeat task
        async def _heartbeat():
            while state.status == "running":
                await asyncio.sleep(15)
                if state.status == "running":
                    await q.put({"type": "heartbeat", "ts": datetime.now().isoformat()})
        
        heartbeat_task = asyncio.create_task(_heartbeat())

        assert proc.stdout is not None
        async for line in proc.stdout:
            text = line.decode(errors="ignore").rstrip("\n")
            
            # Emit structured events for UI
            structured_event = _parse_log_line_to_event(text, task_id)
            if structured_event:
                await q.put(structured_event)
            
            # Also emit raw log (strip ANSI codes)
            clean_text = _strip_ansi_codes(text)
            msg = {"type": "log", "text": clean_text, "ts": datetime.now().isoformat()}
            state.messages.append(msg)
            
            # artifact hints
            _detect_artifacts_from_line(state, text)
            
            # Parse findings from log if present
            _parse_findings_from_line(state, text)

        rc = await proc.wait()
        heartbeat_task.cancel()
        
        state.return_code = rc
        state.finished_at = datetime.now().isoformat()
        state.status = "succeeded" if rc == 0 else "failed"
        
        # Final KPI update
        kpis = _compute_final_kpis(state.findings)
        await q.put({"type": "kpi_update", "data": kpis, "ts": state.finished_at})
        await q.put({"type": "completed", "data": {"success": rc == 0, "kpis": kpis}, "ts": state.finished_at})
        await q.put("__A2A_EOF__")

    asyncio.create_task(_runner())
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
    return " ".join(cmd_parts)


def _detect_artifacts_from_line(state: TaskState, line: str) -> None:
    # Heuristics: capture report path, pdf path, audit jsonl, csv appended
    line_l = line.lower()
    def _add(art_id: str, path: str):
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
    
    # Strip ANSI escape codes first
    line = _strip_ansi_codes(line)
    
    # Map actual backend agents to frontend IDs
    agent_patterns = {
        "ADVANCEDHARMONIZATIONAGENT": "harmonization-agent",
        "ADVANCEDCOLLISIONDETECTOR": "collision-detector",
        "CONSTITUTIONEUVERIFIER": "constitution-eu-verifier",
        "FUNDAMENTALRIGHTSAGENT": "fundamental-rights-agent",
        "COMPETENCEAGENT": "competence-agent",
        "ADVANCEDDELEGATIONCHECKER": "delegation-checker",
        "ADVANCEDTEMPORALLOGICAGENT": "temporal-logic-agent",
        "ADVANCEDSTRUCTUREAGENT": "structure-agent",
        "ADVANCEDLANGUAGEREVIEWER": "language-reviewer",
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
    
    line_upper = line.upper().replace(" ", "").replace("_", "")
    
    for agent_key, agent_id in agent_patterns.items():
        if agent_key in line_upper:
            if "START" in line.upper() or "RUNNING" in line.upper():
                return {
                    "type": "agent_status",
                    "data": {
                        "agent": agent_id,
                        "id": agent_id,
                        "name": agent_display_names.get(agent_id),
                        "status": "running",
                        "progress": 50,
                    },
                    "ts": datetime.now().isoformat(),
                }
            elif "OUTPUT" in line.upper() or "COMPLETE" in line.upper():
                return {
                    "type": "agent_status",
                    "data": {
                        "agent": agent_id,
                        "id": agent_id,
                        "name": agent_display_names.get(agent_id),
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
    """Compute final KPIs from findings."""
    conflicts = sum(1 for f in findings if f.get("type") == "collision" or f.get("collision_data"))
    quality_issues = sum(1 for f in findings if f.get("type") == "gap")
    score = max(0, 100 - conflicts * 10 - quality_issues * 5)
    
    return {
        "conflicts": conflicts,
        "qualityIssues": quality_issues,
        "score": score
    }



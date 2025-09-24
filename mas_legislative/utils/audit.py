import json
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

try:
    from langchain_core.callbacks import BaseCallbackHandler
except Exception:
    # Optional dependency; guard import to avoid hard failure if not installed yet
    class BaseCallbackHandler:  # type: ignore
        pass

from mas_legislative.utils.runlog import append_audit_event, get_default_audit_path

# --- Global LLM token accounting (per run) ---
_LLM_TOTAL_INPUT_TOKENS: int = 0
_LLM_TOTAL_OUTPUT_TOKENS: int = 0
_LLM_CALLS: int = 0
_SEEN_RESP_SIGS: set = set()

try:
    import tiktoken  # type: ignore
except Exception:  # pragma: no cover
    tiktoken = None  # type: ignore


def _count_tokens_text(text: str) -> int:
    try:
        if tiktoken is None:
            # Fallback approximation by whitespace tokens
            return len((text or "").split())
        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text or ""))
    except Exception:
        return len((text or "").split())


def _resp_sig(response: Any) -> str:
    try:
        rid = getattr(response, "id", None) or getattr(response, "uid", None)
        if not rid:
            meta = getattr(response, "response_metadata", {}) or {}
            rid = meta.get("id") or meta.get("token_usage_request_id")
        if not rid:
            rid = str(hash(str(getattr(response, "content", "")) + str(getattr(response, "llm_output", {}))))
        return str(rid)
    except Exception:
        return str(hash(str(response)))


def record_llm_token_usage(prompt: str, response: Any) -> None:
    """Record token usage from a ChatOpenAI response; safe no-op on failure.

    This complements LangChain callbacks to also capture direct helper calls.
    """
    global _LLM_TOTAL_INPUT_TOKENS, _LLM_TOTAL_OUTPUT_TOKENS, _LLM_CALLS
    try:
        sig = _resp_sig(response)
        if sig in _SEEN_RESP_SIGS:
            return
        _SEEN_RESP_SIGS.add(sig)

        usage = {}
        try:
            usage = (getattr(response, "llm_output", {}) or {}).get("token_usage", {}) or {}
        except Exception:
            usage = {}

        in_tok = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        out_tok = int(usage.get("completion_tokens") or usage.get("output_tokens") or usage.get("generation_tokens") or 0)

        # Conservative fallback via encoding when provider didn't return usage
        if in_tok == 0 and isinstance(prompt, str):
            in_tok = _count_tokens_text(prompt)
        if out_tok == 0:
            out_text = (getattr(response, "content", None) or "")
            out_tok = _count_tokens_text(str(out_text)) if out_text else 0

        _LLM_TOTAL_INPUT_TOKENS += int(in_tok)
        _LLM_TOTAL_OUTPUT_TOKENS += int(out_tok)
        _LLM_CALLS += 1

        # Persist a compact audit line for this call's usage
        try:
            append_audit_event({
                "type": "llm_token_usage",
                "input_tokens": int(in_tok),
                "output_tokens": int(out_tok),
                "calls": _LLM_CALLS,
            })
        except Exception:
            pass
    except Exception:
        # Never raise from accounting
        pass


def record_llm_token_usage_from_usage(token_usage: dict) -> None:
    """Record token usage from a raw token_usage dict (callbacks path)."""
    global _LLM_TOTAL_INPUT_TOKENS, _LLM_TOTAL_OUTPUT_TOKENS, _LLM_CALLS
    try:
        in_tok = int((token_usage or {}).get("prompt_tokens") or (token_usage or {}).get("input_tokens") or 0)
        out_tok = int((token_usage or {}).get("completion_tokens") or (token_usage or {}).get("output_tokens") or (token_usage or {}).get("generation_tokens") or 0)
        _LLM_TOTAL_INPUT_TOKENS += int(in_tok)
        _LLM_TOTAL_OUTPUT_TOKENS += int(out_tok)
        _LLM_CALLS += 1
        append_audit_event({
            "type": "llm_token_usage",
            "input_tokens": int(in_tok),
            "output_tokens": int(out_tok),
            "calls": _LLM_CALLS,
        })
    except Exception:
        pass


def get_llm_token_totals() -> Dict[str, int]:
    """Return cumulative LLM token totals for the current run."""
    return {
        "input_tokens": int(_LLM_TOTAL_INPUT_TOKENS),
        "output_tokens": int(_LLM_TOTAL_OUTPUT_TOKENS),
        "calls": int(_LLM_CALLS),
    }


class LangChainAuditCallbackHandler(BaseCallbackHandler):
    """Callback handler to capture detailed LangChain/LCEL events into the JSONL audit.

    This handler writes event dictionaries to the same JSONL file used for RunRecord
    entries. Events are lightweight and include timestamps and minimal payloads.
    """

    def __init__(self, session_id: Optional[str] = None) -> None:
        self.session_id = session_id or datetime.now().strftime("%Y%m%d-%H%M%S")
        # Track input token counts for starts to estimate when providers don't report usage
        self._pending_input_tokens: list[int] = []

    def _write(self, event: Dict[str, Any]) -> None:
        try:
            event["type"] = event.get("type", "callback_event")
            event["session_id"] = self.session_id
            event["timestamp"] = datetime.now().isoformat(timespec="seconds")
            append_audit_event(event)
        except Exception:
            # Never raise from observability
            pass

    # LLM lifecycle
    def on_llm_start(self, serialized: Dict[str, Any], prompts: List[str], **kwargs: Any) -> None:  # type: ignore[override]
        try:
            name = "llm"
            try:
                if isinstance(serialized, dict):
                    name = serialized.get("id") or serialized.get("name") or "llm"
            except Exception:
                name = "llm"
            self._write({
                "type": "llm_start",
                "name": name,
                "prompts": [p[:400] for p in (prompts or [])],
            })
            # Pre-count input tokens to use as fallback if end has no token_usage
            try:
                in_tokens = sum(_count_tokens_text(p or "") for p in (prompts or []))
                self._pending_input_tokens.append(int(in_tokens))
            except Exception:
                self._pending_input_tokens.append(0)
        except Exception:
            pass

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:  # type: ignore[override]
        try:
            token_usage = getattr(response, "llm_output", {}).get("token_usage", {})
        except Exception:
            token_usage = {}
        self._write({
            "type": "llm_end",
            "token_usage": token_usage,
        })
        # Aggregate per-run totals
        try:
            if token_usage:
                record_llm_token_usage_from_usage(token_usage)
            else:
                # Fallback: use pending input count and estimate output tokens from response content
                in_tok = int(self._pending_input_tokens.pop(0) if self._pending_input_tokens else 0)
                out_text = ""
                try:
                    out_text = getattr(response, "content", None) or ""
                    if not out_text:
                        gens = getattr(response, "generations", [])
                        if gens and isinstance(gens, list):
                            # gens: List[List[Generation]]; take first text
                            try:
                                out_text = str(getattr(gens[0][0], "text", ""))
                            except Exception:
                                out_text = ""
                except Exception:
                    out_text = ""
                out_tok = _count_tokens_text(out_text or "")
                record_llm_token_usage_from_usage({"prompt_tokens": in_tok, "completion_tokens": out_tok})
        except Exception:
            pass

    def on_llm_error(self, error: Exception, **kwargs: Any) -> None:  # type: ignore[override]
        self._write({
            "type": "llm_error",
            "error": str(error),
        })

    # Chain lifecycle
    def on_chain_start(self, serialized: Dict[str, Any], inputs: Any, **kwargs: Any) -> None:  # type: ignore[override]
        keys = []
        try:
            if isinstance(inputs, dict):
                keys = list(inputs.keys())
        except Exception:
            keys = []
        try:
            name = "chain"
            if isinstance(serialized, dict):
                name = serialized.get("id") or serialized.get("name") or "chain"
            self._write({
                "type": "chain_start",
                "name": name,
                "inputs_keys": keys,
            })
        except Exception:
            pass

    def on_chain_end(self, outputs: Any, **kwargs: Any) -> None:  # type: ignore[override]
        out_keys = []
        try:
            if isinstance(outputs, dict):
                out_keys = list(outputs.keys())
        except Exception:
            out_keys = []
        self._write({
            "type": "chain_end",
            "outputs_keys": out_keys,
        })

    def on_chain_error(self, error: Exception, **kwargs: Any) -> None:  # type: ignore[override]
        self._write({
            "type": "chain_error",
            "error": str(error),
        })

    # Tool lifecycle (if any)
    def on_tool_start(self, serialized: Dict[str, Any], input_str: str, **kwargs: Any) -> None:  # type: ignore[override]
        try:
            name = "tool"
            if isinstance(serialized, dict):
                name = serialized.get("name", "tool")
            self._write({
                "type": "tool_start",
                "name": name,
                "input_preview": (input_str or "")[:300],
            })
        except Exception:
            pass

    def on_tool_end(self, output: str, **kwargs: Any) -> None:  # type: ignore[override]
        self._write({
            "type": "tool_end",
            "output_preview": (output or "")[:300],
        })

    def on_tool_error(self, error: Exception, **kwargs: Any) -> None:  # type: ignore[override]
        self._write({
            "type": "tool_error",
            "error": str(error),
        })


class AuditManager:
    """High-level audit utilities: provenance, prompt version tracking, compliance reporting."""

    def __init__(self, output_dir: str) -> None:
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    def record_prompt_version(self, agent_name: str, prompt_hash: str, prompt_files: str) -> None:
        event = {
            "type": "prompt_version",
            "agent": agent_name,
            "prompt_hash": prompt_hash,
            "prompt_files": prompt_files,
        }
        append_audit_event(event)

    def record_claim_provenance(self, agent_name: str, field_path: str) -> None:
        event = {
            "type": "claim_provenance",
            "agent": agent_name,
            "field_path": field_path,
        }
        append_audit_event(event)

    def generate_compliance_report(self, findings: List[Dict[str, Any]], *, filename: Optional[str] = None) -> str:
        """Create a concise compliance report covering legal-citation standards.

        Checks include: pinpoint citations present, dual evidence availability,
        canonical source linkage presence, and citation format quality.
        """
        def _has_pinpoint(c: str) -> bool:
            try:
                tokens = [t.strip().lower() for t in c.replace("·", " ").replace(";", " ").split()]
                return any(x in tokens for x in ["art.", "§", "rn.", "abs.", "satz"]) or ("ecli:" in c.lower())
            except Exception:
                return False

        total = len(findings or [])
        citations_total = 0
        pinpoints = 0
        dual_evidence_hits = 0
        canonical_bound = 0

        for f in findings or []:
            cits = f.get("citations") or []
            citations_total += len(cits)
            pinpoints += sum(1 for c in cits if _has_pinpoint(c))

            det = f.get("details") or {}
            dual = False
            try:
                # Path 1: normalized norm_evidence entries
                nev = det.get("norm_evidence") or {}
                if isinstance(nev, dict):
                    for _tok, ev in list(nev.items())[:3]:
                        if not isinstance(ev, dict):
                            continue
                        if ev.get("target") and (ev.get("url") or ev.get("doc_id")):
                            dual = True
                            break
                # Path 2: evidence_snippet + (evidence_url or doc_id)
                if not dual and isinstance(det.get("evidence_snippet"), dict):
                    es = det.get("evidence_snippet") or {}
                    if es.get("target") and (det.get("evidence_url") or es.get("doc_id")):
                        dual = True
                # Path 3: PDF anchor coverage (anchor_coverage_enrichment)
                if not dual:
                    pam = det.get("pdf_anchor_matches") or []
                    if isinstance(pam, list) and len(pam) > 0:
                        dual = True
                # Path 4: Alternate key used by some agents/tools
                if not dual:
                    psm = det.get("pdf_section_matches") or {}
                    sims = psm.get("similarities") if isinstance(psm, dict) else []
                    if isinstance(sims, list) and sims:
                        try:
                            thr = float(os.getenv("EVIDENCE_PDF_MIN_SCORE", "0.5"))
                        except Exception:
                            thr = 0.5
                        for row in sims:
                            try:
                                sc = float(row.get("normalized_score", row.get("similarity_score", row.get("score", 0.0))) or 0.0)
                            except Exception:
                                sc = 0.0
                            if sc >= thr:
                                dual = True
                                break
            except Exception:
                dual = dual or False

            if dual:
                dual_evidence_hits += 1

            if f.get("canonical_sources"):
                canonical_bound += 1

        report = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "total_findings": total,
            "citation_count": citations_total,
            "pinpoint_citations": pinpoints,
            "pinpoint_rate": (pinpoints / max(citations_total, 1)),
            "dual_evidence_rate": (dual_evidence_hits / max(total, 1)),
            "canonical_binding_rate": (canonical_bound / max(total, 1)),
            "notes": [
                "Pinpoint citations should cover each legal reference (BGH-standard)",
                "Findings should include dual evidence (source passage + PDF anchor)",
                "Canonical URIs should be recorded for statutes and case law",
            ],
        }

        path = filename or os.path.join(self.output_dir, f"compliance_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        append_audit_event({"type": "artifact", "kind": "compliance_report", "path": path})
        return path



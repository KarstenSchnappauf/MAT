import sys
import os
import time
from datetime import datetime
from typing import List, Dict, Any, Optional

from mas_legislative.agents.base import BaseAgent, Finding, AgentScratchpad
from mas_legislative.config import *

from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
from langchain_core.runnables import (
    RunnableBranch,
    RunnablePassthrough,
    RunnableParallel,
    RunnableLambda,
)

from mas_legislative.utils.logger import logger
from mas_legislative.utils.prompt_loader import load_prompt
from mas_legislative.tools.retrieval import (
    EU_LAW_COLLECTION,
    QDRANT_COLLECTION,
)


class AdvancedHarmonizationAgent(BaseAgent):
    """
    Advanced Harmonization Agent (GPT-5/O compatible)

    Aufgabe: Bestimme für relevante EU-Normen den Harmonisierungsmodus (Voll-/Mindest-/gemischt)
    und trage Öffnungsklauseln und Anwendungsbereich zusammen. Ergebnis wird in
    scratchpad.harmonization_profile abgelegt und als Finding (type=note) bereitgestellt.
    """

    def __init__(self):
        super().__init__()

        # Load externalized system prompt if available; otherwise use robust built-in
        _pb = load_prompt("harmonization_agent", lang="de")
        self.system_prompt = _pb.text if _pb else (
            "Du bist ein EU-Harmonisierungs-Analyst.\n"
            "Bestimme für die einschlägigen EU-Normen: instrument_type (Verordnung/Richtlinie/Entscheidung), "
            "harmonisation_mode (full/minimum/mixed/n.a.), und dokumentiere Öffnungsklauseln (Artikel mit Kurz-Zitat).\n"
            "Pflicht: Zitiere mindestens eine maßgebliche Stelle (Art./Abs. oder Erwägungsgrund) als Pinpoint aus dem Kontext.\n"
            "Berücksichtige Art. 288 AEUV (Verordnung: unmittelbar anwendbar) und sektorale Öffnungen (z. B. Art. 193 AEUV).\n"
            "Antworte ausschließlich als JSON-Objekt mit: { 'issue', 'confidence', 'citations', 'details': { 'harmonization_profile': { 'instrument_type', 'harmonisation_mode', 'opening_clauses': [ { 'article': str, 'quote': str } ], 'scope': str, 'celex_refs': [str] } } }\n"
        )
        try:
            self.system_prompt = self.system_prompt.replace("{", "{{").replace("}", "}}")
        except Exception:
            pass

        # Configure model (prefer O/GPT-5 as in other agents)
        _model = get_agent_model("ADVANCED_HARMONIZATION_AGENT") if 'get_agent_model' in globals() else AGENT_MODEL
        try:
            if str(_model).lower().startswith(("o", "gpt-5")):
                self.llm = ChatOpenAI(model=_model, temperature=1, openai_api_key=OPENAI_API_KEY)
            else:
                self.llm = ChatOpenAI(model=_model, temperature=AGENT_TEMPERATURE, openai_api_key=OPENAI_API_KEY)
        except Exception:
            self.llm = ChatOpenAI(model=_model, temperature=1, openai_api_key=OPENAI_API_KEY)

        # Prompt template
        self.primary_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt),
            ("user", (
                "DRAFT_CHUNK:\n{chunk}\n\nRETRIEVED_CONTEXT:\n{context}\n\n"
                "Erstelle die Harmonisierungsanalyse gemäß JSON-Format."
            )),
        ])

        # Collections preference (EU first)
        self.preferred_collections = [EU_LAW_COLLECTION, QDRANT_COLLECTION]
        self.confidence_threshold = 0.6

    # ============= LCEL Chain =============
    def create_lcel_analysis_chain(self):
        """Override base to provide this agent's LCEL chain to the graph."""
        return self.create_harmonization_lcel_chain()

    def create_harmonization_lcel_chain(self):
        """LCEL chain to derive harmonization profile and persist into scratchpad."""
        return (
            RunnablePassthrough.assign(
                # lightweight markers for instrument detection from context
                eu_markers=lambda x: self._detect_eu_markers(x.get("context", "")),
                custom_prompt=lambda x: (x.get("custom_prompt") or (getattr(x.get("scratchpad"), "custom_prompt", "") if x.get("scratchpad") else "")),
            )
            | (self.primary_prompt | self.llm)
            | RunnableLambda(lambda x: self._parse_harmonization_response(x.content))
            | RunnableLambda(self._persist_profile_to_scratchpad)
        )

    # ============= Helpers =============
    def _detect_eu_markers(self, context: str) -> Dict[str, bool]:
        c = (context or "").lower()
        return {
            "has_directive": ("richtlinie" in c) or ("directive" in c),
            "has_regulation": ("verordnung" in c) or ("regulation" in c),
            "has_tfeu": ("aeuv" in c) or ("tfeu" in c),
        }

    def _parse_harmonization_response(self, raw: str) -> Finding:
        try:
            import json
            data = json.loads(raw.strip())
        except Exception:
            data = {
                "issue": "Harmonisierungsanalyse (parsable JSON fehlte)",
                "confidence": 0.3,
                "citations": [],
                "details": {"harmonization_profile": {"harmonisation_mode": "n.a."}},
            }
        issue = str(data.get("issue", "Harmonisierungsanalyse"))
        confidence = float(data.get("confidence", 0.5) or 0.5)
        citations = data.get("citations", []) or []
        details = data.get("details", {}) if isinstance(data.get("details"), dict) else {}
        f = Finding(
            issue=issue,
            confidence=confidence,
            severity="info",
            type="note",
            citations=citations if isinstance(citations, list) else [],
            details=details,
            doctrine=["harmonisation"],
        )
        return f

    def _persist_profile_to_scratchpad(self, finding: Finding) -> Finding:
        try:
            # The LCEL chain receives/returns only the value; we need closure state access via thread-local? Not available.
            # Instead, we annotate the Finding so the graph wrapper attaches it to scratchpad after run().
            if finding and isinstance(finding.details, dict):
                prof = finding.details.get("harmonization_profile") or finding.details.get("harmonisation_profile") or {}
                if isinstance(prof, dict):
                    # Store a normalized key for downstream consumers
                    finding.details["_normalized_harmonization_profile"] = {
                        "instrument_type": str(prof.get("instrument_type", "")).lower(),
                        "harmonisation_mode": str(prof.get("harmonisation_mode", prof.get("harmonization_mode", ""))).lower() or "n.a.",
                        "opening_clauses": prof.get("opening_clauses", []),
                        "scope": prof.get("scope", ""),
                        "celex_refs": prof.get("celex_refs", []),
                    }
        except Exception:
            pass
        return finding

    # ============= Public API =============
    def run(self, chunk: str, context: str, scratchpad: Optional[AgentScratchpad] = None) -> Finding:  # type: ignore[override]
        if scratchpad is None:
            scratchpad = AgentScratchpad()
        start = time.time()
        logger.log_agent_start("HARMONIZATION_AGENT", "harmonization_analysis", {
            "chunk_preview": chunk[:150],
        })

        # Execute LCEL chain
        try:
            chain = self.create_harmonization_lcel_chain()
            finding: Finding = chain.invoke({
                "chunk": chunk,
                "context": context,
                "scratchpad": scratchpad,
                "custom_prompt": getattr(scratchpad, "custom_prompt", ""),
            })
            # Log the raw AI message (best-effort): re-run prompt|llm to capture content when available
            try:
                raw = (self.primary_prompt | self.llm).invoke({"chunk": chunk, "context": context}).content
                if isinstance(raw, str) and raw.strip():
                    logger.log_agent_ai_message("HARMONIZATION_AGENT", raw, kind="assistant", meta={"stage": "lcel_chain"})
            except Exception:
                pass
        except Exception:
            # Fallback non-LCEL path
            out = (self.primary_prompt | self.llm).invoke({"chunk": chunk, "context": context})
            try:
                if isinstance(out.content, str) and out.content.strip():
                    logger.log_agent_ai_message("HARMONIZATION_AGENT", out.content, kind="assistant", meta={"stage": "fallback"})
            except Exception:
                pass
            finding = self._parse_harmonization_response(out.content)

        # Persist profile into scratchpad for downstream agents
        try:
            det = finding.details or {}
            prof = det.get("_normalized_harmonization_profile") or det.get("harmonization_profile") or det.get("harmonisation_profile") or {}
            if isinstance(prof, dict):
                scratchpad.harmonization_profile = prof
                # track insight
                scratchpad.agent_insights.setdefault("AdvancedHarmonizationAgent", [])
                scratchpad.agent_insights["AdvancedHarmonizationAgent"].append(
                    f"mode={prof.get('harmonisation_mode','n.a.')}; instr={prof.get('instrument_type','')}"
                )
        except Exception:
            pass

        # Minimal telemetry
        try:
            dt = time.time() - start
            finding.performance_metrics = (finding.performance_metrics or {})
            finding.performance_metrics.update({"agent_runtime_s": round(dt, 3)})
        except Exception:
            pass

        return finding



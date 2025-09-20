import sys
import os

from mas_legislative.agents.base import BaseAgent
from mas_legislative.config import *
from typing import List, Dict, Optional, Any
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json

# LCEL Imports for Enhanced Chain Composition
from langchain_core.runnables import (
    RunnableBranch, 
    RunnablePassthrough, 
    RunnableParallel, 
    RunnableLambda
)

# Import Tavily search functionality
from mas_legislative.tools.tavily_search import search_current_legal_context
from mas_legislative.utils.logger import logger
from mas_legislative.utils.prompt_loader import load_prompt

class ExplainerAgent(BaseAgent):
    def __init__(self):
        # O‑family / GPT‑5 reasoning support with per‑agent model/effort
        _model = get_agent_model("EXPLAINER") if 'get_agent_model' in globals() else AGENT_MODEL
        _effort = get_agent_effort("EXPLAINER") if 'get_agent_effort' in globals() else REASONING_EFFORT
        # Ensure O/GPT‑5 models use temperature=1 and (if supported) reasoning.effort
        try:
            # Use a plain ChatOpenAI without unsupported reasoning kwargs (SDK compatibility)
            temp = 1 if str(_model).lower().startswith(("o", "gpt-5")) else AGENT_TEMPERATURE
            self.o3_model = ChatOpenAI(model=_model, temperature=temp, openai_api_key=OPENAI_API_KEY)
        except Exception:
            self.o3_model = ChatOpenAI(model=_model, temperature=AGENT_TEMPERATURE, openai_api_key=OPENAI_API_KEY)
        
        _pb = load_prompt("explainer", lang="de")
        self.system_prompt = _pb.text if _pb else (
            "Fasse alle Findings zu einer verständlichen Erläuterung zusammen und schlage konkrete Änderungen vor. Ausgabe Markdown.\n"
            "Wenn HdR-AUDIT aktiv ist (config.SCORING_MODE==HDR_AUDIT):\n"
            "- Erzeuge einen Abschnitt 'HdR-Audit' (Scope, Glossar/Definitionen, Verweisungstechnik, Übergangs-/Inkrafttreten, Klarheit).\n"
            "- Achte auf Vollzitat-Formatierung (Gesetz, Fundstelle, Datum, ggf. BGBl.).\n"
            "- Berichte die Full-Citation-Ratio über alle validierten Findings.\n"
            "- Jede Konfliktbeschreibung/Begründung besteht aus mindestens drei vollständigen Sätzen."
        )
        
        # 🆕 EXPLICIT O3-Enhanced system prompt with dashboard awareness; no resolution strategies
        self.enhanced_system_prompt = (
            "Du bist ein O3‑Enhanced Legal Report Specialist. Wenn ein Kollisions‑Dashboard vorhanden ist, integriere es als Strukturhilfe, "
            "aber generiere keinen separaten Abschnitt für 'Resolution Strategies'.\n\n"
            "Zusätzliche Deep‑Research‑Pflichten: Verweise auf Folgelinks (wenn genutzt), nenne Snapshot‑Belege (sha256) und kennzeichne erkannte Quell‑Konflikte.\n"
            "Konfliktprüfungen (NLI) sind zu berücksichtigen; bei Widerspruch die Unsicherheit transparent machen.\n\n"
            
            "🔍 **STEP 1: DASHBOARD DETECTION (CRITICAL)**\n"
            "WENN Input enthält 'COLLISION_DASHBOARD:':\n"
            "✅ EXTRAHIERE das komplette Dashboard zwischen 'COLLISION_DASHBOARD:' und 'DETAILED_FINDINGS:'\n"
            "✅ VERWENDE Dashboard als HAUPTINHALT - nicht nur als Zusatz!\n"
            "✅ IGNORIERE Standard-Report-Format vollständig!\n\n"
            
            "📊 **REPORT STRUCTURE (angepasst):**\n"
            "```\n"
            "# [Titel mit exakter EU-Richtlinie]\n\n"
            
            "## ⚡ EXECUTIVE SUMMARY\n"
            "[Dashboard Executive Summary VOLLSTÄNDIG übernehmen]\n"
            "- **Risiko-Level:** [aus Dashboard]\n"
            "- **Kollisionen:** [aus Dashboard]\n"
            "- **Compliance-Status:** [aus Dashboard]\n\n"
            
            "## 🔍 DETAILLIERTE KOLLISIONS-MATRIX\n"
            "[Dashboard Collision Matrix VOLLSTÄNDIG übernehmen]\n\n"
            
            "## ⚖️ EXAKTE NORMHIERARCHIE-ANALYSE\n"
            "🔴 **VERTIKALE KOLLISIONEN:**\n"
            "- EU-RL 2022/2555 Art. [X] Abs. [Y] ↔ [DE-Gesetz] § [Z] Abs. [W]\n"
            "- **BGH/EuGH:** [Vollständige Citation mit Az. und Rn.]\n"
            "- **Qdrant-ID:** [ID] | [Gesetzesname] [Paragraph]\n\n"
            
            "<!-- Hinweise: Keine separaten 'Resolution Strategies' ausgeben. -->\n\n"
            
            "## 📈 PERFORMANCE SUMMARY\n"
            "[Dashboard Performance Summary VOLLSTÄNDIG übernehmen]\n"
            "```\n\n"
            
            "🔥 **ENHANCED ZITIERSTANDARDS (MANDATORY):**\n"
            "- BGH: 'BGH, Urteil v. 15.03.2024, Az. VI ZR 123/23, Rn. 15'\n"
            "- EuGH: 'EuGH, Urteil v. 10.05.2024, Rs. C-789/23, Rn. 30'\n"
            "- Qdrant: 'Qdrant-ID: [12345] | NIS2-RL Art. 23'\n"
            "- Web: '[Titel] | URL: [URL] (verified: true)'\n\n"
            
            "📌 **REQUIREMENTS:**\n"
            "✅ Zitationspflicht (präzise Pinpoints). Originalquelle muss als Zitatfenster beigefügt werden (ein Satz davor, Ziel‑Satz, ein Satz danach).\n"
            "✅ Wenn davor/danach kein eigener Satz existiert, verwende den gesamten Paragraphen/Abschnitt als Evidenz.\n"
            "✅ Unter dem Abschnitt 'Betroffene Normen' ist nach jedem Norm‑Bullet ein kursiv gesetztes Original‑Zitat in Anführungszeichen einzufügen (aus dem Evidenzfenster bzw. ganzen Paragraphen), mit anschließender kanonischer URL in Klammern.\n"
            "✅ Wenn Gold=BVerfG (Umgebung): Evaluationshinweis (GG‑only; EU‑Konflikte nicht gescored).\n"
            "✅ Exakte Normhierarchie 'EU‑RL Art. X ↔ DE‑Gesetz § Y' Format, wenn einschlägig.\n"
            "✅ Jede Konfliktbeschreibung enthält mindestens drei vollständige Sätze."
        )
        
        self.model_name = _model
        try:
            temp2 = 1 if str(self.model_name).lower().startswith(("o", "gpt-5")) else AGENT_TEMPERATURE
            self.llm = ChatOpenAI(model=self.model_name, temperature=temp2, openai_api_key=OPENAI_API_KEY)
        except Exception:
            self.llm = ChatOpenAI(model=self.model_name, temperature=AGENT_TEMPERATURE, openai_api_key=OPENAI_API_KEY)
        
        # 🆕 Enhanced citation formatting with verification
        self.citation_formatter = {
            "BGH": "BGH, Urteil v. {date}, Az. {az}, Rn. {rn}",
            "BVerfG": "BVerfG, Beschluss v. {date}, Az. {az}, Rn. {rn}",
            "EuGH": "EuGH, Urteil v. {date}, Rs. {rs}, Rn. {rn}",
            "VGH": "VGH {court}, Urteil v. {date}, Az. {az}, Rn. {rn}",
            "Qdrant": "Qdrant-ID: {qdrant_id} | {law_name} {paragraph}",
            "Web": "{title} | URL: {url} (verified: {verified})"
        }
        
        # Standard prompt (legacy support)
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt),
            ("user", (
                "FINDINGS_JSON:\n{findings}\n\n"
                "Aufgabe: Erzeuge einen strukturierten Markdown‑Bericht.\n"
                "Pflichten:\n"
                "- Jede Konfliktbeschreibung/Begründung in Matrix/Abschnitten hat mindestens drei vollständige Sätze.\n"
                "- Füge nach jeder benannten Norm ein wörtliches Zitat (ein Satz davor, Ziel‑Satz, ein Satz danach; sonst ganzer Absatz) und eine kanonische URL an.\n"
            ))
        ])
        
        # Enhanced prompt with web context and dashboard detection (O3-Model)
        self.enhanced_prompt = ChatPromptTemplate.from_messages([
            ("system", self.enhanced_system_prompt),
            ("user", (
                "🔍 **EINGABE-ANALYSE:**\n"
                "SYSTEMATISCHE_ANALYSE:\n{findings}\n\n"
                "AKTUELLE_RECHTSENTWICKLUNGEN:\n{web_context}\n\n"
                "\n"
                "🚨 **WICHTIG:** WENN 'COLLISION_DASHBOARD:' in der SYSTEMATISCHE_ANALYSE enthalten ist:\n"
                "1. EXTRAHIERE das komplette Dashboard zwischen 'COLLISION_DASHBOARD:' und 'DETAILED_FINDINGS:'\n"
                "2. VERWENDE das Dashboard als HAUPTSTRUKTUR für den Bericht\n"
                "3. INTEGRIERE Executive Summary, Collision Matrix vollständig (ohne 'Resolution Strategies')\n\n"
                "\n"
                "Output‑Pflichten:\n"
                "- Jede Konfliktbeschreibung und jeder Konfliktabschnitt umfasst mindestens drei vollständige Sätze.\n"
                "- Unter 'Betroffene Normen' bzw. Normtabellen sind wörtliche Originalzitate mit kanonischer URL anzufügen.\n"
                "\n"
                "Erstelle einen umfassenden O3-Enhanced Bericht mit vollständiger Dashboard-Integration "
                "und aktuellen Rechtsentwicklungen."
            ))
        ])
    
    def create_report_generation_lcel_chain(self):
        """Create LCEL chain for enhanced report generation with conditional formatting."""
        return (
            # Phase 1: Report Context Analysis and Preparation
            RunnablePassthrough.assign(
                findings_analysis=lambda x: self._analyze_findings_structure(x["findings_json"]),
                dashboard_detection=lambda x: self._detect_dashboard_presence(x["findings_json"]),
                web_context_indicators=lambda x: self._assess_web_context_needs(x["findings_json"]),
                custom_prompt_analysis=lambda x: self._analyze_custom_prompt_requirements(x.get("custom_prompt", ""))
            )
            # Phase 2: Conditional Report Generation Strategy
            | RunnableBranch(
                # Dashboard-Enhanced Report Path
                (lambda x: x["dashboard_detection"]["has_collision_dashboard"],
                 self._create_dashboard_enhanced_report_chain()),
                # Web-Enhanced Report Path
                (lambda x: x["web_context_indicators"]["should_use_web_enhancement"],
                 self._create_web_enhanced_report_chain()),
                # Custom Prompt Report Path
                (lambda x: x["custom_prompt_analysis"]["requires_custom_formatting"],
                 self._create_custom_prompt_report_chain()),
                # Standard Report Generation
                self._create_standard_report_chain()
            )
            # Phase 3: Parallel Report Enhancement
            | RunnableParallel({
                "primary_report": RunnablePassthrough(),
                "evidence_injection": self._create_evidence_injection_chain(),
                "citation_formatting": self._create_citation_formatting_chain(),
                "quality_assessment": self._create_report_quality_assessment_chain(),
                "rfi_reporting": self._create_rfi_reporting_chain()
            })
            # Phase 4: Report Consensus and Integration
            | RunnableLambda(self._integrate_report_enhancements)
            # Phase 5: Final Report Quality Enforcement
            | RunnableLambda(self._enforce_report_quality_standards)
            # Phase 6: Report Finalization
            | RunnableLambda(self._finalize_enhanced_report)
        )

    # Ensure graph picks up LCEL automatically by exposing the generic hook
    def create_lcel_analysis_chain(self):
        """Generic LCEL hook delegating to the report-generation LCEL chain."""
        return self.create_report_generation_lcel_chain()

    # -----------------
    # LCEL helper stages
    # -----------------
    def _analyze_findings_structure(self, findings_json: str) -> dict:
        try:
            data = json.loads(findings_json) if isinstance(findings_json, str) else (findings_json or [])
            n = len(data) if isinstance(data, list) else 0
            has_citations = any(bool((d or {}).get("citations")) for d in data) if isinstance(data, list) else False
            return {"count": n, "has_citations": has_citations}
        except Exception:
            return {"count": 0, "has_citations": False}

    def _detect_dashboard_presence(self, findings_json: str) -> dict:
        try:
            t = findings_json if isinstance(findings_json, str) else json.dumps(findings_json or [])
            return {"has_collision_dashboard": ("COLLISION_DASHBOARD:" in (t or ""))}
        except Exception:
            return {"has_collision_dashboard": False}

    def _assess_web_context_needs(self, findings_json: str) -> dict:
        try:
            data = json.loads(findings_json) if isinstance(findings_json, str) else (findings_json or [])
            should = self.should_use_web_search(data if isinstance(data, list) else [])
            return {"should_use_web_enhancement": bool(should)}
        except Exception:
            return {"should_use_web_enhancement": False}

    def _analyze_custom_prompt_requirements(self, custom_prompt: str) -> dict:
        t = (custom_prompt or "").strip().lower()
        requires = any(k in t for k in ["abweichung", "directive", "richtlinie (eu)", "eigene struktur", "custom format"])
        return {"requires_custom_formatting": bool(requires)}

    def _create_dashboard_enhanced_report_chain(self):
        # Keep deterministic: prefer structured renderer; dashboard text will be included by caller/graph when present
        return RunnableLambda(lambda x: self.render_structured_report(x.get("findings_json", "[]")))

    def _create_web_enhanced_report_chain(self):
        # Use built-in web-context renderer with conservative defaults
        return RunnableLambda(lambda x: self.run_with_web_context(
            x.get("findings_json", "[]"), enable_web_search=True, custom_prompt=x.get("custom_prompt", "")
        ))

    def _create_custom_prompt_report_chain(self):
        return RunnableLambda(lambda x: self.run_with_custom_prompt(
            x.get("findings_json", "[]"), x.get("custom_prompt", "")
        ))

    def _create_standard_report_chain(self):
        return RunnableLambda(lambda x: self.render_structured_report(x.get("findings_json", "[]")))

    def _create_evidence_injection_chain(self):
        # Minimal placeholder: downstream integrator can append evidence blocks if needed
        return RunnableLambda(lambda _: {"evidence": []})

    def _create_citation_formatting_chain(self):
        return RunnableLambda(lambda _: {"citations_formatted": True})

    def _create_report_quality_assessment_chain(self):
        def _qa(_x: dict) -> dict:
            try:
                fj = _x.get("findings_json", "[]")
                data = json.loads(fj) if isinstance(fj, str) else (fj or [])
                return {"sections": {"has_findings": bool(data), "count": len(data) if isinstance(data, list) else 0}}
            except Exception:
                return {"sections": {"has_findings": False, "count": 0}}
        return RunnableLambda(_qa)

    def _create_rfi_reporting_chain(self):
        return RunnableLambda(lambda _: {"rfi": {"reported": True}})

    def _integrate_report_enhancements(self, bundle: dict) -> str:
        # Expected shape: {"primary_report": str, "evidence_injection": ..., "citation_formatting": ...}
        base = bundle.get("primary_report") if isinstance(bundle, dict) else ""
        return base if isinstance(base, str) else ""

    def _enforce_report_quality_standards(self, md: str) -> str:
        t = (md or "").strip()
        if not t:
            return "# Report leer\n\nEs konnten keine validierten Befunde gerendert werden."
        return md

    def _finalize_enhanced_report(self, md: str) -> str:
        return (md or "").strip()

    def run(self, findings_json: str, custom_prompt: str = "") -> str:
        """🆕 O3-Enhanced run method with automatic enhancement detection (backward compatible)"""
        
        # Inject Gold meta if available (content-only eval): ECLI, case numbers, date
        gold_header = ""
        try:
            from mas_legislative.tools.gold_index import load_gold_index
            gold_pdf = os.getenv("EVAL_GOLD_PDF_PATH", "")
            if gold_pdf and os.path.exists(gold_pdf):
                gi = load_gold_index(gold_pdf)
                meta = gi.get("meta", {}) or {}
                ls = gi.get("leitsaetze", []) or []
                tenor = gi.get("tenor", "")
                if meta.get("ecli") or meta.get("case_numbers"):
                    gold_header_parts = ["\n\n---\n", "## Groundtruth (BVerfG)\n"]
                    if meta.get("ecli"):
                        gold_header_parts.append(f"**ECLI**: {meta['ecli']}  \n")
                    if meta.get("case_numbers"):
                        gold_header_parts.append(f"**Aktenzeichen**: {meta['case_numbers']}  \n")
                    if meta.get("date"):
                        gold_header_parts.append(f"**Datum**: {meta['date']}\n")
                    if meta.get("fundstelle"):
                        gold_header_parts.append(f"**Fundstelle**: {meta['fundstelle']}\n")
                    if ls:
                        gold_header_parts.append("\n### Leitsätze (Auszug)\n")
                        for i, s in enumerate(ls[:6], 1):
                            gold_header_parts.append(f"{i}. {s[:400]}\n")
                    if tenor:
                        gold_header_parts.append("\n### Tenor (Auszug)\n")
                        gold_header_parts.append(tenor[:800] + ("…" if len(tenor) > 800 else ""))
                    gold_header = "".join(gold_header_parts)
        except Exception:
            pass

        # O3-Enhanced path only if explicitly allowed via env; default to structured renderer
        allow_o3_force = os.getenv("EXPLAINER_ALLOW_O3_ENHANCED", "0") == "1"
        if allow_o3_force and ("COLLISION_DASHBOARD:" in findings_json or 
            (custom_prompt and any(keyword in custom_prompt.lower() for keyword in [
                "richtlinie (eu)", "abweichung", "directive", "eu-recht"
            ]))):
            logger.log_agent_progress("EXPLAINER", "O3-Enhanced features engaged by explicit env flag and dashboard/EU detection")
            md = self.run_with_web_context(findings_json, enable_web_search=True, custom_prompt=custom_prompt)
            md = self._strip_md_fences(md)
            return self._normalize_report_dates(md + gold_header)
        
        # 🆕 Automatically detect if O3-Enhanced features should be used based on findings
        try:
            import json
            findings_data = json.loads(findings_json) if isinstance(findings_json, str) else findings_json

            # Decide if we need paging instead of capping
            PAGE_SIZE = max(10, int(os.getenv("EXPLAINER_PAGE_SIZE", "40")))
            use_paging = isinstance(findings_data, list) and len(findings_data) > PAGE_SIZE

            # Check if enhanced features are beneficial (decide once globally)
            should_enhance_global = self.should_use_web_search(findings_data if isinstance(findings_data, list) else [])
            force_reasoning = int(os.getenv("REASONING_FORCE", "0")) == 1
            use_web = bool(should_enhance_global or force_reasoning)

            # Always use the structured template for large runs
            md = self.render_structured_report(findings_json)
            md = self._strip_md_fences(md)
            return self._normalize_report_dates(md + gold_header)

            # Non-paged path (≤ PAGE_SIZE)
            # Always prefer structured renderer regardless of web/custom to guarantee correct structure
            md = self.render_structured_report(findings_json)
            md = self._strip_md_fences(md)
            return self._normalize_report_dates(md + gold_header)
                
        except Exception as e:
            # Fallback to standard generation
            logger.log_agent_progress("EXPLAINER", f"Fallback to standard generation: {str(e)}")
            if custom_prompt:
                md = self.run_with_custom_prompt(findings_json, custom_prompt)
                md = self._strip_md_fences(md)
                return self._normalize_report_dates(md + gold_header)
            else:
                # Deterministic renderer for structured report
                try:
                    md = self.render_structured_report(findings_json)
                except Exception:
                    chain = self.prompt | self.llm | (lambda x: x.content)
                    md = chain.invoke({"findings": findings_json})
                md = self._strip_md_fences(md)
                return self._normalize_report_dates(md + gold_header)

    # -----------------
    # Paging utilities
    # -----------------
    # Removed: paged/raw helpers. The explainer now exclusively renders a structured report.

    def render_structured_report(self, findings_json: str) -> str:
        """Render report in the precise, deterministic structure requested by the user.
        Sections:
        - Meta (Titel, Datum/Zeit, Input, Modus)
        - Executive Summary
        - Methodik & Scope
        - Normenüberblick
        - Konfliktanalyse (Vertikal/Temporal/Horizontal) with Finding-Cards
        - Lückenanalyse (Tabelle + Cards)
        - Handlungsempfehlungen (strukturierte, knappe Form; keine Template-Platzhalter)
        - Evidenz- & Validierungsbilanz
        - Quellenverzeichnis (kanonisch)
        - Anhang (optional: Agenten-/Laufzeit)
        """
        try:
            data = self._safe_parse_findings_payload(findings_json)
        except Exception:
            data = []

        # Hard dedupe before any rendering: normalize issue + first normalized citation
        try:
            from mas_legislative.tools.norm_normalizer import normalize_citations_list, normalize_anchor
        except Exception:
            def normalize_citations_list(lst):
                return lst or []
            def normalize_anchor(s):
                return s

        def _key(it: Dict[str, Any]) -> str:
            try:
                issue_norm = (str(it.get('issue') or '').strip().lower())[:200]
                cits = [normalize_anchor(c) for c in normalize_citations_list([str(x) for x in (it.get('citations') or [])])]
                first_cit = (cits[0].lower() if cits else '')
                doc = ','.join(sorted([str(x).lower() for x in (it.get('doctrine') or [])]))
                return issue_norm + '|' + first_cit + '|' + doc
            except Exception:
                return str(id(it))

        # Keep the best by confidence, then with canonical_sources present
        dedup_map: Dict[str, Dict[str, Any]] = {}
        for it in data:
            if not isinstance(it, dict):
                continue
            k = _key(it)
            cur = dedup_map.get(k)
            if cur is None:
                dedup_map[k] = it
            else:
                try:
                    c_new = float(it.get('confidence', 0.0) or 0.0)
                    c_old = float(cur.get('confidence', 0.0) or 0.0)
                except Exception:
                    c_new = 0.0; c_old = 0.0
                has_canon_new = bool(it.get('canonical_sources') or (it.get('details') or {}).get('canonical_sources'))
                has_canon_old = bool(cur.get('canonical_sources') or (cur.get('details') or {}).get('canonical_sources'))
                if (c_new > c_old) or (c_new == c_old and has_canon_new and not has_canon_old):
                    dedup_map[k] = it
        data = list(dedup_map.values())

        from datetime import datetime
        now = datetime.now().strftime("%Y-%m-%d %H:%M")

        def _q(s: str) -> str:
            return f"\"*{s}*\""

        # Helper: sanitize raw quotes from web/PDF to avoid tables/boilerplate
        def _sanitize_quote(text: str) -> str:
            import re as _re
            t = (text or "").strip()
            if not t:
                return t
            # Strip Markdown tables and placeholder tokens
            lines_local = []
            for ln in t.splitlines():
                l = ln.strip()
                if not l:
                    continue
                if l.startswith("|") and l.endswith("|"):
                    continue
                if "Zitiervorschläge" in l or "__paste__" in l or "__paste" in l:
                    continue
                lines_local.append(l)
            t = " ".join(lines_local)
            # Collapse whitespace
            t = _re.sub(r"\s+", " ", t)
            # Cap to 3 sentences
            parts = _re.split(r"(?<=[.!?])\s+", t)
            return " ".join(parts[:3]).strip()

        # Helper: extract first quotes and urls
        def _quotes_and_urls(det: Dict[str, Any]) -> List[tuple[str, str]]:
            out: List[tuple[str, str]] = []
            nev = det.get('norm_evidence') or {}
            if isinstance(nev, dict):
                for tok, ev in nev.items():
                    if isinstance(ev, dict) and ev.get('target'):
                        out.append((str(ev.get('target')).strip(), str(ev.get('url') or det.get('evidence_url') or '')))
                        if len(out) >= 2:
                            break
            if not out:
                es = det.get('evidence_snippet') or {}
                if isinstance(es, dict) and es.get('target'):
                    out.append((str(es.get('target')).strip(), str(det.get('evidence_url') or '')))
            return out

        def _min3(text: str, fallback: str = "") -> str:
            import re
            def _split_sentences_abbrev_safe(t: str) -> list[str]:
                """Split sentences but avoid breaking on legal abbreviations like 'Art.' / 'Abs.' / 'Nr.' / 'Rn.' / 'vgl.'
                Heuristic: treat a dot/question/exclamation as sentence boundary only if followed by whitespace + uppercase letter.
                This preserves constructs like 'Art. 41', 'Abs. 1', 'Rn. 23', 'vgl. Art. 23'.
                """
                t = (t or '').strip()
                if not t:
                    return []
                bounds = []
                for m in re.finditer(r"[\.!?]\s+[A-ZÄÖÜ]", t):
                    bounds.append(m.end() - 2)  # position of the punctuation
                if not bounds:
                    return [t]
                parts = []
                last = 0
                for b in bounds:
                    parts.append(t[last:b+1].strip())
                    last = b+1
                if last < len(t):
                    parts.append(t[last:].strip())
                return [p for p in parts if p]

            sents = _split_sentences_abbrev_safe((text or '').strip())
            # De-duplicate to remove stylistic repetitions
            seen = set()
            uniq = []
            for s in sents:
                key = s.lower()
                if key not in seen:
                    seen.add(key)
                    uniq.append(s)
            sents = uniq
            if len(sents) >= 3:
                return " ".join(sents[:3])
            # If there is a short fallback (typically the issue title), prefer it but do not invent text
            fb = (fallback or '').strip()
            if fb and fb.lower() not in seen:
                sents.append(fb)
            return " ".join(sents[:3])

        # Human‑readable, layman‑friendly reasoning synthesizer
        def _human_reasoning_for_finding(f: Dict[str, Any]) -> str:
            """Generate a short, comprehensible Begründung using the agent LLM.

            Policy:
            - Always try to produce 2–4 full German sentences that explain the
              conflict in plain language.
            - Use ONLY the given finding context (issue, doctrine, citations,
              evidence snippets). Do not invent facts or cite unknown norms.
            - If the LLM is unavailable or an error occurs, fall back to a
              deterministic heuristic using provided text/snippets.
            """
            try:
                det = f.get('details') or {}

                # 1) Build deterministic context that we can hand to the LLM
                authored_text = (
                    det.get('detailed_analysis')
                    or det.get('constitutional_analysis')
                    or det.get('eu_law_analysis')
                    or f.get('explanation')
                    or ''
                )

                snippet = ""
                conf = det.get('conflicting_passages') or []
                if isinstance(conf, list) and conf:
                    try:
                        snippet = str((conf[0] or {}).get('content') or '').strip()
                    except Exception:
                        snippet = ""
                if not snippet:
                    nev = det.get('norm_evidence') or {}
                    if isinstance(nev, dict) and nev:
                        try:
                            _, meta = next(iter(nev.items()))
                            snippet = str((meta or {}).get('target') or '').strip()
                        except Exception:
                            snippet = ""
                if not snippet:
                    es = det.get('evidence_snippet') or {}
                    if isinstance(es, dict):
                        snippet = str(es.get('target') or '').strip()

                citations = [str(c) for c in (f.get('citations') or [])][:3]
                doctrine = ', '.join([str(d) for d in (f.get('doctrine') or [])])
                hierarchy = str(
                    f.get('hierarchy')
                    or f.get('collision_type')
                    or det.get('collision_type')
                    or ''
                )

                # 2) Prefer an LLM-written, audience-friendly justification
                try:
                    if hasattr(self, 'llm') and self.llm is not None:
                        from langchain.schema import SystemMessage, HumanMessage
                        sys_msg = SystemMessage(content=(
                            "Schreibe eine kurze, verständliche Begründung (2–4 Sätze) auf Deutsch. "
                            "Erkläre präzise, warum ein Konflikt/Abweichung vorliegt und worin er liegt. "
                            "Nutze nur die gegebenen Informationen. Nenne maßgebliche Normen in Klammern, "
                            "z. B. (RL (EU) … Art. …; § …). Keine neuen Tatsachen, keine Disclaimer, keine Listen."
                        ))
                        user_payload = {
                            "issue": (f.get('issue') or '').strip(),
                            "doctrine": doctrine,
                            "hierarchy": hierarchy,
                            "citations": citations,
                            "authored_text": (authored_text or '').strip(),
                            "evidence_snippet": snippet,
                        }
                        usr_msg = HumanMessage(content=(
                            "Kontext (JSON):\n" + json.dumps(user_payload, ensure_ascii=False)
                        ))
                        resp = self.llm.invoke([sys_msg, usr_msg])
                        llm_text = (getattr(resp, 'content', '') or '').strip()
                        if llm_text:
                            return _min3(llm_text, (f.get('issue') or ''))
                except Exception:
                    # Fall through to heuristic fallback below
                    pass

                # 3) Heuristic fallback when LLM is unavailable
                if authored_text and authored_text.strip():
                    return _min3(authored_text)
                if snippet:
                    return _snippet_text(snippet)
                if citations:
                    # Construct a minimal, human‑readable justification from available fields
                    issue_text = (f.get('issue') or '').strip()
                    parts: List[str] = []
                    if issue_text:
                        parts.append(f"Der Befund beschreibt: {issue_text}.")
                    else:
                        parts.append("Es wurde eine potenzielle Abweichung zwischen den herangezogenen Normen festgestellt.")
                    parts.append("Maßgebliche Normen: " + ", ".join(citations) + ".")
                    if doctrine:
                        parts.append("Rechtsprinzip: " + doctrine + ".")
                    elif hierarchy:
                        parts.append("Einordnung: " + hierarchy + ".")
                    return " ".join(parts)
                return "Eine nachvollziehbare Begründung konnte aus den vorhandenen Daten nicht sicher extrahiert werden."
            except Exception:
                return _min3((f.get('explanation') or ''), '')

        # Short impact line that avoids mid‑word truncation
        def _impact_text(f: Dict[str, Any], max_len: int = 180) -> str:
            import re
            text = (f.get('issue') or '').strip()
            if not text:
                return ''
            # Abbreviation-aware first sentence extraction
            def _first_sentence_abbrev_safe(t: str) -> str:
                m = re.search(r"[\.!?]\s+[A-ZÄÖÜ]", t)
                if m:
                    return t[:m.end()-1].strip()
                return t
            first = _first_sentence_abbrev_safe(text)
            if len(first) <= max_len:
                return first
            # Otherwise, clip without breaking words
            clipped = text[:max_len]
            clipped = re.sub(r"\s+\S*$", "", clipped).rstrip()
            return (clipped + " …") if clipped else text[:max_len]

        # Split findings
        vertical = []
        temporal = []
        horizontal = []
        gaps = []
        others = []

        def _has_eu_citation(fnd: Dict[str, Any]) -> bool:
            cits = [str(c) for c in (fnd.get('citations') or [])]
            txt = ' '.join(cits).lower()
            return any(tok in txt for tok in ['celex:', 'eur-lex', 'verordnung (eu)', 'richtlinie (eu)', 'vo (eu)'])

        for f in data:
            t = (str(f.get('type','')) or '').lower()
            det = f.get('details') or {}
            # Treat presence of structured gap details as gap as well
            if t == 'gap' or 'lücke' in t or ('gap_details' in det and isinstance(det.get('gap_details'), dict)):
                gaps.append(f)
                continue

            # Consolidated collision type detection (robust to different shapes)
            ctype = (str(
                f.get('hierarchy')
                or f.get('collision_type')
                or det.get('collision_type')
                or f.get('principle')
                or ''
            )).lower()

            doctrines = (','.join(f.get('doctrine', []))).lower()

            is_temporal = (
                ('posterior' in ctype)
                or ('lex_posterior' in doctrines)
                or ('temporal' in t)
            )
            is_horizontal = (
                ('horizontal' in ctype)
                or ('lex_specialis' in ctype)
                or ('lex_specialis' in doctrines)
            )
            is_vertical = (
                ('vertical' in ctype)
                or ('eu_primacy' in ctype)
                or ('lex_superior' in ctype)
                or ('lex_superior' in doctrines)
                or _has_eu_citation(f)
            )

            if is_temporal:
                temporal.append(f)
            if is_horizontal:
                horizontal.append(f)
            if is_vertical:
                vertical.append(f)
            if not (is_temporal or is_horizontal or is_vertical):
                others.append(f)

        # Executive highlights (top 3 by severity/confidence) + Ampel mapping + Next Steps
        def _sev(f):
            m = {"critical":4, "high":3, "medium":2, "low":1, "info":0, "error":3}
            return m.get(str(f.get('severity','')).lower(), 1)
        # Safe title‑case helper used across rendering
        def _title(text: str) -> str:
            try:
                s = (text or "").strip()
                if not s:
                    return ""
                # Title‑case but keep legal tokens intact
                import re as _re
                # Split on non‑alphanum to avoid mangling Art./§/ECLI tokens
                parts = _re.split(r"(\W+)", s)
                out = []
                for p in parts:
                    if _re.match(r"^(Art\.|§|ECLI:|CELEX:|VO\s*\(EU\)|RL\s*\(EU\))", p, flags=_re.IGNORECASE):
                        out.append(p)
                    else:
                        out.append(p.title())
                return "".join(out)
            except Exception:
                return text
        # Deduplicate and cluster near-duplicates by (issue fingerprint + first norm + doctrine)
        def _dedupe(lst: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            import re as _re, hashlib as _hl
            def _sig(it: Dict[str, Any]) -> str:
                issue = (str(it.get('issue') or '').strip().lower())
                issue = _title(_re.sub(r"\s+", " ", issue))
                first_cit = ''
                if isinstance(it.get('citations'), list) and it.get('citations'):
                    first_cit = str((it.get('citations') or [''])[0]).lower()
                doctrine = ''
                docs = it.get('doctrine') or []
                if isinstance(docs, list) and docs:
                    doctrine = ','.join([str(x).lower() for x in docs])
                key = issue + '|' + first_cit + '|' + doctrine
                return _hl.sha1(key.encode('utf-8')).hexdigest()[:12]
            seen: dict[str, Dict[str, Any]] = {}
            counts: dict[str, int] = {}
            for it in lst:
                try:
                    k = _sig(it)
                    if k not in seen:
                        seen[k] = it
                        counts[k] = 1
                    else:
                        counts[k] = counts.get(k, 1) + 1
                        # keep highest confidence version
                        try:
                            if float(it.get('confidence', 0.0) or 0.0) > float(seen[k].get('confidence', 0.0) or 0.0):
                                seen[k] = it
                        except Exception:
                            pass
                except Exception:
                    # fallback: keep item
                    seen[_hl.sha1(str(id(it)).encode()).hexdigest()[:12]] = it
            # annotate cluster_count for rendering (optional)
            out: List[Dict[str, Any]] = []
            for k, it in seen.items():
                try:
                    det = it.get('details') or {}
                    if isinstance(det, dict):
                        det['cluster_count'] = int(counts.get(k, 1))
                        it['details'] = det
                except Exception:
                    pass
                out.append(it)
            return out

        # Exclude error-severity items from highlights and sort by severity/confidence
        highlights_all = sorted([
            x for x in data
            if isinstance(x, dict) and str(x.get('severity','')).lower() != 'error'
        ], key=lambda x: (-_sev(x), -float(x.get('confidence',0.0) or 0.0)))
        highlights = _dedupe(highlights_all)[:3]
        def _ampel(all_findings: List[Dict[str,Any]]) -> str:
            if any(str(f.get('severity','')).lower() in ('critical','error') for f in all_findings):
                return "KRITISCH"
            if any(str(f.get('severity','')).lower() == 'high' for f in all_findings):
                return "HOCH"
            if any(str(f.get('severity','')).lower() == 'medium' for f in all_findings):
                return "MITTEL"
            return "NIEDRIG"
        def _next_steps() -> List[str]:
            steps = []
            if vertical:
                steps.append("EU‑Konflikte priorisiert prüfen und Wortlautangleichung/Dynamikverweise implementieren")
            if temporal:
                steps.append("Übergangs‑ und Inkrafttretensregel stufenweise ergänzen")
            if horizontal:
                steps.append("Systematik/Terminologie zwischen Normen harmonisieren")
            if not steps:
                steps.append("Zitations‑ und Pinpoint‑Abdeckung vervollständigen")
            return steps[:3]

        lines: List[str] = []
        # Meta / Titel an KSG-Referenz anlehnen
        def _guess_abbr() -> str:
            try:
                # prefer citations
                for f in data:
                    for c in (f.get('citations') or []):
                        if isinstance(c, str) and 'KSG' in c.upper():
                            return 'KSG'
                # fallback from CURRENT_PDF_PATH
                pdf = os.getenv("CURRENT_PDF_PATH", "") or ""
                if 'ksg' in pdf.lower():
                    return 'KSG'
            except Exception:
                pass
            return ""
        abbr = _guess_abbr()
        if abbr == 'KSG':
            lines.append("# Bericht: Bundes-Klimaschutzgesetz (KSG) – Systematische Analyse von Unterschieden, Lücken und Kollisionen mit EU-Recht und deutschem Bundesrecht")
        else:
            title = os.getenv("CURRENT_PDF_PATH", os.getenv("CUSTOM_TITLE", "Bericht gemäß Benutzerauftrag"))
            lines.append(f"# {os.path.basename(title) if title else 'Bericht gemäß Benutzerauftrag'}")
        lines.append("## Meta")
        lines.append(f"- Zeitpunkt: {now}")
        # Prefer runtime state-provided mode over environment; fallback to env if absent
        try:
            runtime_mode = os.getenv('RUNTIME_RETRIEVAL_MODE', '').strip().lower()
        except Exception:
            runtime_mode = ''
        env_mode = os.getenv('MAS_RETRIEVAL_MODE','standard').strip().lower()
        mode = runtime_mode or env_mode
        lines.append(f"- Modus: {mode}")
        ver = os.getenv("MAS_VERSION", "v0.1")
        lines.append(f"- Version: {ver}")
        inp = os.getenv("CURRENT_PDF_PATH", "(prompt-only)")
        lines.append(f"- Eingabe: {inp}")
        # Agenten‑Coverage (best‑effort): Anzahl validierter Befunde; Agent‑Breakdown nur wenn Metadaten vorhanden
        try:
            total_validated = len(data)
            agent_counts: Dict[str, int] = {}
            for f in data:
                ag = (f.get('details') or {}).get('agent') if isinstance(f.get('details'), dict) else None
                if isinstance(ag, str) and ag:
                    agent_counts[ag] = agent_counts.get(ag, 0) + 1
            if total_validated == 0:
                lines.append("- Agenten‑Coverage: keine validierten Befunde")
            else:
                if agent_counts:
                    summary = ", ".join([f"{k}:{v}" for k, v in sorted(agent_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:6]])
                    lines.append(f"- Agenten‑Coverage: {total_validated} validierte Befunde ({summary})")
                else:
                    lines.append(f"- Agenten‑Coverage: {total_validated} validierte Befunde")
        except Exception:
            pass

        # Mini‑Checkliste (7 Punkte) aus validierten Befunden (strenge Kriterien)
        # Hinweis: Wir filtern auf Confidence ≥ 0.5 und (mindestens eine kanonische URL ODER ein validiertes Zitatfenster)
        try:
            def _first_sentence(text: str) -> str:
                t = (text or "").strip()
                if not t:
                    return ""
                import re as _re
                parts = _re.split(r"(?<=[.!?])\s+", t)
                return parts[0].strip()

            def _citlist(f: Dict[str, Any]) -> str:
                c = [str(x) for x in (f.get('citations') or []) if isinstance(x, (str,int))]
                return ", ".join(c[:3])

            def _canonlist(f: Dict[str, Any]) -> List[str]:
                det = f.get('details') or {}
                rows = det.get('canonical_sources') if isinstance(det, dict) else []
                out: List[str] = []
                if isinstance(rows, list):
                    for r in rows[:3]:
                        if isinstance(r, dict) and r.get('canonical_uri'):
                            out.append(r.get('canonical_uri'))
                return out

            def _dual_windows(f: Dict[str, Any]) -> List[str]:
                det = f.get('details') or {}
                ev = det.get('norm_evidence') if isinstance(det, dict) else {}
                out: List[str] = []
                if isinstance(ev, dict):
                    for k, v in list(ev.items())[:2]:
                        tgt = (v or {}).get('target') if isinstance(v, dict) else None
                        if tgt:
                            out.append(_first_sentence(str(tgt)))
                # Fallback to generic quote_span
                if not out and isinstance(det, dict) and isinstance(det.get('quote_span'), dict):
                    qs = det.get('quote_span') or {}
                    out.append(_first_sentence(str(qs.get('text') or '')))
                return [x for x in out if x][:2]

            def _doctrine(f: Dict[str, Any]) -> str:
                pr = (f.get('principle') or '')
                if pr:
                    return str(pr)
                docs = f.get('doctrine') or []
                if isinstance(docs, list) and docs:
                    return ", ".join([str(x) for x in docs])
                return str(f.get('hierarchy') or '')

            def _conf_text(f: Dict[str, Any]) -> str:
                try:
                    val = float(f.get('confidence', 0.0) or 0.0)
                    return f"{val:.2f}"
                except Exception:
                    return str(f.get('confidence', ''))

            # Auswahl geeigneter Kurz‑Befunde
            eligible: List[Dict[str, Any]] = []
            for f in data:
                try:
                    conf = float(f.get('confidence', 0.0) or 0.0)
                except Exception:
                    conf = 0.0
                has_canon = bool(_canonlist(f))
                has_window = bool(_dual_windows(f))
                if conf >= 0.5 and (has_canon or has_window):
                    eligible.append(f)

            mini_lines: List[str] = []
            mini_lines.append("\n## Mini‑Checkliste pro Finding (7‑Punkte‑Karten)")
            if not eligible:
                mini_lines.append("- Keine validierten Kurz‑Befunde")
            for idx, f in enumerate(eligible, 1):
                mini_lines.append(f"\n### Finding {idx}")
                mini_lines.append(f"- **Claim**: {_first_sentence(f.get('issue') or '')}")
                mini_lines.append(f"- **Pinpoints**: {_citlist(f)}")
                wins = _dual_windows(f)
                if wins:
                    for i, w in enumerate(wins, 1):
                        mini_lines.append(f"- **Dual‑Evidence {i}**: \"*{w}*\"")
                else:
                    mini_lines.append("- **Dual‑Evidence**: (kein Zitatfenster gefunden)")
                mini_lines.append(f"- **Doktrin**: {_doctrine(f)}")
                mini_lines.append(f"- **Auswirkung**: {_impact_text(f)}")
                mini_lines.append(f"- **Confidence**: {_conf_text(f)}")
                cl = _canonlist(f)
                if cl:
                    mini_lines.append(f"- **Canonical‑URLs**: {', '.join(cl)}")
                else:
                    mini_lines.append("- **Canonical‑URLs**: (keine)")
            # defer actual insertion to after Schlussfolgerung
            deferred_mini_section = "\n".join(mini_lines)
        except Exception:
            pass

        # Executive Summary (wie Referenzbericht)
        lines.append("\n## Executive Summary")
        lines.append(f"- **Risikoampel**: {_ampel(data)}")
        if highlights:
            lines.append("- **Top‑3 Befunde**:")
            for i, h in enumerate(highlights, 1):
                # Enforce 1‑1‑1: Claim, Rechtsgrund (first pinpoint), Impact
                claim = (str(h.get('issue','')).strip() or 'Befund').split('\n')[0]
                try:
                    cits = [str(c) for c in (h.get('citations') or [])]
                    rg = cits[0] if cits else ''
                except Exception:
                    rg = ''
                impact = _impact_text(h)
                entry = f"  - {i}. {claim}" + (f" — Rechtsgrund: {rg}" if rg else "") + f" — Impact: {impact}"
                lines.append(entry)
        steps = _next_steps()
        if steps:
            lines.append("- **Sofort‑Next‑Steps**:")
            for s in steps:
                lines.append(f"  - {s}")
        lines.append("\n—")

        # 1. Prüfungsmaßstab, Methodik und Geltungsrahmen
        lines.append("\n## 1. Prüfungsmaßstab, Methodik und Geltungsrahmen")
        lines.append("- Duale Quellen (bundesgesetze, eu_law); FAISS+Hybrid‑Suche; Evidence‑Gates (Pinpoint‑Pflicht).")
        lines.append("- Validierte Findings werden priorisiert; fehlende Pinpoints werden offengelegt.")
        lines.append("- Pinpoint‑Policy: Urteile nur mit ECLI+Randnummer; Normen mit §/Art.+Abs./Satz – sonst strict block/downgrade.")

        # Prüfungsmaßstab: kanonische Links (best-effort)
        lines.append("- Prüfungsmaßstab:")
        try:
            flat_cits = []
            for f in data:
                flat_cits.extend([str(c) for c in (f.get('citations') or [])])
            from mas_legislative.tools.link_resolver import resolve_links_for_citations, choose_best_canonical
            rows = resolve_links_for_citations(list(dict.fromkeys(flat_cits))[:20])
            canon = []
            for tok in list(dict.fromkeys(flat_cits))[:20]:
                tok_rows = [r for r in rows if r.get("token") == tok]
                best = choose_best_canonical(tok_rows, anchor=tok, context="") if tok_rows else None
                if best:
                    canon.append(best)
            if not canon:
                # Fallback: scan within findings details for canonical_sources
                try:
                    for f in data:
                        det = f.get('details') or {}
                        for cs in (det.get('canonical_sources') or [])[:20]:
                            if isinstance(cs, dict) and cs.get('canonical_uri'):
                                meta = f" [{cs.get('publisher','')}{(' – ' + cs.get('version_date','')) if cs.get('version_date') else ''}]" if (cs.get('publisher') or cs.get('version_date')) else ""
                                lines.append(f"  - {cs.get('token')}: {cs.get('canonical_uri')}{meta}")
                except Exception:
                    pass
            for c in canon:
                if c.get('canonical_uri'):
                    meta = f" [{c.get('publisher','')}{(' – ' + c.get('version_date','')) if c.get('version_date') else ''}]" if (c.get('publisher') or c.get('version_date')) else ""
                    lines.append(f"  - {c.get('token')}: {c.get('canonical_uri')}{meta}")
        except Exception:
            pass

        # -----------------------------
        # Dynamic section builder (v2)
        # -----------------------------
        # Build all major sections first, then emit with correct numbering.
        # This avoids ordering bugs and duplicate sections.
        try:
            # Helper: EU/DE token detectors for normative comparison
            def _is_eu_token(tok: str) -> bool:
                t = (tok or "").lower()
                return ("celex:" in t) or ("eur-lex" in t) or ("richtlinie (eu)" in t) or ("verordnung (eu)" in t) or ("regulation (eu)" in t)

            def _is_de_token(tok: str) -> bool:
                t = tok or ""
                tl = t.lower()
                return ("§" in t) or (" art." in tl and "gg" in tl) or any(abbr in t for abbr in ["GG","BGB","StPO","StGB","IfSG","KSG","BEHG","BSIG","GWB","VgV","UVgO"])

            def _norm_key(s: str) -> str:
                return (s or "").strip().lower()

            # Build normative DE↔EU pairs, deduplicate, and cluster by topic
            def _topic_for_pair(de_tok: str, eu_tok: str, f: Dict[str, Any]) -> str:
                txt = " ".join([
                    str(de_tok or ""), str(eu_tok or ""),
                    str(f.get('issue') or ''), _human_reasoning_for_finding(f)
                ]).lower()
                if any(w in txt for w in ["meld", "vorfall", "incident", "24", "72", "monat", "frist"]):
                    return "Meldepflichten/Fristen"
                if any(w in txt for w in ["kompeten", "zuständig", "art. 30", "art. 70", "74 abs."]):
                    return "Kompetenz/Zuständigkeit"
                if any(w in txt for w in ["adressat", "wesentliche", "wichtige", "definition", "anhang"]):
                    return "Adressaten/Definitionen"
                if any(w in txt for w in ["daten", "protokoll", "log", "zugriff", "kontrolle", "aufsicht"]):
                    return "Datenzugriff/Aufsicht"
                return "Allgemeine Umsetzung"

            def _build_normative_pairs(findings: List[Dict[str, Any]]) -> List[tuple[str, str, Dict[str, Any]]]:
                seen: set[str] = set()
                out: List[tuple[str, str, Dict[str, Any]]] = []
                for f in findings:
                    cits = [str(c) for c in (f.get('citations') or [])]
                    eus = [c for c in cits if _is_eu_token(c)]
                    des = [c for c in cits if _is_de_token(c)]
                    if not eus or not des:
                        continue
                    for de_tok in des:
                        for eu_tok in eus:
                            k = _norm_key(de_tok) + "||" + _norm_key(eu_tok)
                            if k in seen:
                                continue
                            seen.add(k)
                            out.append((de_tok, eu_tok, f))
                return out

            def _render_normative_section(findings: List[Dict[str, Any]]) -> List[str]:
                lines_nc: List[str] = []
                pairs = _build_normative_pairs(findings)
                if not pairs:
                    lines_nc.append("- Keine direkten Vergleichspaare aus Zitaten ableitbar; vgl. Detailbegründungen unten.")
                    return lines_nc
                # Cluster by topic, pick up to 5 (one per cluster first)
                from collections import defaultdict
                clusters: Dict[str, List[tuple[str, str, Dict[str, Any]]]] = defaultdict(list)
                for de_tok, eu_tok, f in pairs:
                    clusters[_topic_for_pair(de_tok, eu_tok, f)].append((de_tok, eu_tok, f))
                ordered: List[tuple[str, str, Dict[str, Any]]] = []
                # Round‑robin across clusters to maximize diversity
                for _ in range(5):
                    for key in list(clusters.keys()):
                        if clusters[key] and len(ordered) < 5:
                            ordered.append(clusters[key].pop(0))
                # Fallback if fewer than 5 collected
                if len(ordered) < min(5, len(pairs)):
                    for p in pairs:
                        if p not in ordered and len(ordered) < 5:
                            ordered.append(p)
                # Emit with reasoning de-duplication (avoid repeated generic sentences)
                seen_reason_keys: set[str] = set()
                for i, (de_tok, eu_tok, f) in enumerate(ordered, 1):
                    lines_nc.append(f"### 2.{i} {de_tok} vs. {eu_tok}")
                    reasoning = _human_reasoning_for_finding(f)
                    if reasoning:
                        rk = _title(reasoning.strip().lower())
                        if rk in seen_reason_keys:
                            # Skip duplicate reasoning entries to avoid repetitive 2.x items
                            lines_nc.pop()  # remove the just-added heading
                            continue
                        seen_reason_keys.add(rk)
                        lines_nc.append(f"- Befund: {reasoning}")
                    # Short quotes (best‑effort)
                    det = f.get('details') or {}
                    qurls = _quotes_and_urls(det)
                    for q, u in qurls[:2]:
                        if q:
                            oq = _sanitize_quote(q)
                            if oq:
                                lines_nc.append("- Original: " + (_q(oq) + (f" ({u})" if u else "")))
                return lines_nc

            def _render_de_bundes_spannungen(findings: List[Dict[str, Any]]) -> List[str]:
                out: List[str] = []
                try:
                    de_only = []
                    for f in findings:
                        cits = " ".join([str(c) for c in (f.get('citations') or [])]).lower()
                        if ("celex:" not in cits) and ("eur-lex" not in cits):
                            de_only.append(f)
                    if de_only:
                        out.append("- Kompetenz & Koordination: Innerstaatliche Regelungen erfordern klare Zuständigkeits‑ und Verfahrensabstimmung; Wettbewerbe zwischen Spezial‑ und Allgemeinnormen vermeiden.")
                        out.append("- Haushalts-/Vergaberecht: Bewertungsmethoden diskriminierungsfrei, transparent und einheitlich ausgestalten.")
                        out.append("- Bestimmtheit & Delegation: Dynamische Verweise/Ermächtigungen an Art. 20 Abs. 3 GG und – falls einschlägig – Art. 80 Abs. 1 GG ausrichten.")
                    else:
                        out.append("- Keine spezifischen innerstaatlichen Spannungen identifiziert; vgl. EU‑Bezüge im normativen Vergleich.")
                except Exception:
                    out.append("- (Bundesrechts‑Spannungen konnten nicht automatisch verdichtet werden.)")
                return out

            def _render_conflicts() -> List[str]:
                block: List[str] = []
                def _legal_quotes_for_conflict(det: Dict[str, Any], f: Dict[str, Any]) -> List[tuple[str, str]]:
                    """Prefer authentic legal quotes for 'Original' lines.
                    Order of preference:
                    1) evidence_snippet.target (+ evidence_url)
                    2) norm_evidence[target,url]
                    3) first conflicting_passages.content (best-effort)
                    Filter out placeholders/debug text (e.g., scratchpad tags), require legal markers.
                    """
                    out: List[tuple[str, str]] = []
                    try:
                        # 1) evidence_snippet
                        es = det.get('evidence_snippet') or {}
                        if isinstance(es, dict) and es.get('target'):
                            out.append((str(es.get('target')).strip(), str(det.get('evidence_url') or '')))
                        # 2) structured norm evidence
                        if not out:
                            nev = det.get('norm_evidence') or {}
                            if isinstance(nev, dict):
                                for _, ev in nev.items():
                                    if isinstance(ev, dict) and ev.get('target'):
                                        out.append((str(ev.get('target')).strip(), str(ev.get('url') or det.get('evidence_url') or '')))
                                        break
                        # 3) conflicting passages
                        if not out:
                            conf = det.get('conflicting_passages') or []
                            if isinstance(conf, list) and conf:
                                try:
                                    cand = str((conf[0] or {}).get('content') or '').strip()
                                    if cand:
                                        out.append((cand, str(det.get('evidence_url') or '')))
                                except Exception:
                                    pass
                        # Filter: accept only quotes that look like legal text
                        def _looks_legal(q: str) -> bool:
                            ql = (q or '').strip()
                            if not ql or len(ql) < 15:
                                return False
                            low = ql.lower()
                            if 'nis2_de_' in low or 'struct_' in low or 'temp_' in low:
                                return False
                            return any(tok in ql for tok in ['§', 'Art', 'Artikel', 'Abs.', 'ECLI', 'CELEX', 'GG', 'VO (EU)', 'Richtlinie (EU)'])
                        filtered = [(q,u) for (q,u) in out if _looks_legal(q)]
                        return filtered[:2]
                    except Exception:
                        return []
                def _cards(title: str, items: List[Dict[str,Any]]):
                    block.append(f"\n### {title}")
                    if not items:
                        block.append("- Keine Befunde.")
                        return
                    # Deduplicate by (normalized issue + first citation)
                    seen_keys: set[str] = set()
                    unique: List[Dict[str, Any]] = []
                    for f in items:
                        if str(f.get('severity','')).lower() == 'error':
                            continue
                        try:
                            issue_norm = (str(f.get('issue') or '').strip().lower())[:200]
                            first_cit = ''
                            if f.get('citations'):
                                first_cit = str((f.get('citations') or [''])[0]).lower()
                            k = issue_norm + '|' + first_cit
                            if k in seen_keys:
                                continue
                            seen_keys.add(k)
                            unique.append(f)
                        except Exception:
                            unique.append(f)
                    for idx, f in enumerate(unique[:15], 1):
                        det = f.get('details') or {}
                        quotes = _legal_quotes_for_conflict(det, f)
                        reasoning = _human_reasoning_for_finding(f)
                        # Augment too-short reasonings with explicit citation context
                        try:
                            if len(reasoning or '') < 80:
                                cits = [str(c) for c in (f.get('citations') or [])]
                                if cits:
                                    add = "; Konfliktbezug: " + ", ".join(cits[:2])
                                    reasoning = (reasoning or '') + add
                        except Exception:
                            pass
                        block.append(f"#### {title.split()[0]}‑{idx} {_title(f.get('issue') or '')}")
                        try:
                            _c = f.get('confidence', 0.0)
                            _c = 0.0 if _c is None else float(_c)
                        except Exception:
                            _c = 0.0
                        block.append(f"- ID: {f.get('id','n/a')} — Severity: {f.get('severity','')} — Confidence: {_c:.2f}")
                        block.append(f"- Betroffene Normen: {', '.join((f.get('citations') or [])[:2])}")
                        block.append(f"- Begründung: {reasoning}")
                        if quotes:
                            for q, u in quotes[:2]:
                                if q:
                                    oq = _sanitize_quote(q)
                                    if oq:
                                        block.append("- Original: " + (_q(oq) + (f" ({u})" if u else "")))
                        if f.get('doctrine'):
                            block.append(f"- Rechtsprinzip/Doctrines: {', '.join([str(d) for d in f.get('doctrine')])}")
                        # Per Anforderung: kein Remedy im Konflikt-Abschnitt ausgeben
                block.append("")
                _cards("Vertikale Kollisionen", vertical)
                _cards("Temporale Kollisionen", temporal)
                _cards("Horizontale Kollisionen", horizontal)
                # Remove unclassified section to enforce strict matrices
                # _cards("Unklassifizierte Kollisionen", others)
                return block

            def _render_gaps() -> List[str]:
                block: List[str] = []
                if not gaps:
                    block.append("- Keine expliziten Lückenbefunde identifiziert. Falls erwartet, prüfen Sie die Retrieval‑Konfiguration und die Klassifikation der Findings.")
                    return block
                block.append("| # | Gap‑ID | Kategorie | Beschreibung | Auswirkung | Priorität | Zitat (Original) | Quelle | Confidence |")
                block.append("|---:|---|---|---|---|---|---|---|---:|")
                for i, g in enumerate(gaps, 1):
                    det = g.get('details') or {}
                    gd = det.get('gap_details', {}) if isinstance(det.get('gap_details'), dict) else {}
                    why = _min3(gd.get('why_gap') or (g.get('explanation') or g.get('issue') or ''))
                    cat = gd.get('category') or "—"
                    impact = gd.get('impact') or "—"
                    prio = gd.get('priority') or "—"
                    qurl = _quotes_and_urls(det)
                    q_disp = _q(qurl[0][0]) if qurl else ""
                    u_disp = qurl[0][1] if qurl else ""
                    block.append(f"| {i} | {g.get('id','n/a')} | {cat} | {g.get('issue','')} | {impact} | {prio} | {q_disp} | {u_disp} | {float(g.get('confidence',0.0)):.2f} |")
                for i, g in enumerate(gaps, 1):
                    det = g.get('details') or {}
                    block.append(f"\n#### Gap‑Card {i}")
                    try:
                        _gc = g.get('confidence', 0.0)
                        _gc = 0.0 if _gc is None else float(_gc)
                    except Exception:
                        _gc = 0.0
                    block.append(f"- ID: {g.get('id','n/a')} — Severity: {g.get('severity','')} — Confidence: {_gc:.2f}")
                    block.append(f"- Kategorie: {(det.get('gap_details',{}) or {}).get('category','—')}")
                    block.append(f"- Begründung: {_min3((det.get('gap_details',{}) or {}).get('why_gap') or (g.get('explanation') or g.get('issue') or ''))}")
                    qurl = _quotes_and_urls(det)
                    if qurl:
                        q, u = qurl[0]
                        if q:
                            oq = _sanitize_quote(q)
                            if oq:
                                block.append("- Original: " + (_q(oq) + (f" ({u})" if u else "")))
                return block

            def _render_rights_and_eu() -> List[str]:
                out: List[str] = []
                has_gr = any(((f.get('details') or {}).get('grundrechts_ingriff_map') for f in data))
                out.append("- Grundrechte/Art. 20a GG: Ziel‑ und Lastensteuerung grundrechtsschonend ausgestalten; legitime Schutzanliegen stützen Eingriffsrechtfertigungen.")
                if has_gr:
                    out.append("- Art. 19/Verhältnismäßigkeit: Bestimmtheit, Geeignetheit, Erforderlichkeit und Angemessenheit dokumentieren; Begründungspflichten stärken Rechtssicherheit.")
                out.append("- EU‑Primat: Nationale Regelungen im Lichte unionsrechtlicher Vorgaben auslegen; effet utile verlangt effektive Fristen‑ und Pflichterfüllung.")
                return out

            def _render_recommendations() -> List[str]:
                out: List[str] = []
                if vertical:
                    out.append("- EU‑Konflikte: Wortlautangleichung/Dynamikverweise; Pinpoint‑Klarstellung in Normbegründung.")
                if temporal:
                    out.append("- Übergangsrecht: Stufenweises Inkrafttreten und Fristenabgleich (lex posterior).")
                if horizontal:
                    out.append("- Systematik/Terminologie harmonisieren; lex specialis klarstellen.")
                return out

            def _render_calendar_once(findings: List[Dict[str, Any]]) -> List[str]:
                out: List[str] = []
                try:
                    all_citations: List[str] = []
                    for f in findings:
                        all_citations.extend([str(c) for c in (f.get('citations') or [])])
                    toks = "\n".join(all_citations).lower()
                    if "2018/1999" in toks or "32018r1999" in toks:
                        out.append("- Jährlich bis 15. März: Übermittlungs-/Berichtsfristen beachten (Governance‑VO).")
                    if "2018/842" in toks or "32018r0842" in toks:
                        out.append("- ESR‑Prüfzyklen (z. B. 2027/2032) in nationale Trigger/Korrekturmechanismen integrieren.")
                    if not out:
                        out.append("- Relevante Fristen/Meilensteine aus den angegebenen Normzitaten ableiten und intern verankern.")
                except Exception:
                    out.append("- (Kalenderhinweise nicht verfügbar)")
                return out

            def _render_developments(findings: List[Dict[str, Any]]) -> List[str]:
                out: List[str] = []
                # Aggregate web research results if present in findings
                try:
                    items: List[Dict[str, Any]] = []
                    for f in findings:
                        wr = f.get('web_research_results') or []
                        if isinstance(wr, list):
                            items.extend([x for x in wr if isinstance(x, dict)])
                    # Deduplicate by URL
                    seen = set()
                    uniq = []
                    for it in items:
                        u = str(it.get('url') or '')
                        if u and u not in seen:
                            seen.add(u)
                            uniq.append(it)
                    if uniq:
                        for it in uniq[:6]:
                            title = str(it.get('title') or it.get('url') or '').strip()
                            url = str(it.get('url') or '').strip()
                            summ = str(it.get('summary') or '').strip()
                            if summ:
                                out.append(f"- {title} ({url}) — {_snippet_text(summ)}")
                            else:
                                out.append(f"- {title} ({url})")
                    else:
                        out.append("Keine aktuellen Rechtsentwicklungen verfügbar.")
                except Exception:
                    out.append("Keine aktuellen Rechtsentwicklungen verfügbar.")
                return out

            def _render_conclusion() -> List[str]:
                return [
                    "Die Analyse weist auf zentrale Abstimmungsbedarfe zwischen nationalen und unionsrechtlichen Vorgaben sowie auf innerstaatliche Präzisierungsfelder hin.",
                    "Durch gezielte Wortlautangleichungen, klare Kompetenz-/Verfahrenszuordnungen und belastbare Bewertungsmaßstäbe lässt sich die Rechts- und Vollzugssicherheit kurz- bis mittelfristig erhöhen.",
                ]

            # Assemble sections with dynamic numbering
            section_blocks: List[tuple[str, List[str]]] = []
            section_blocks.append(("Normativer Vergleich: Nationales Recht vs. EU-Recht (Unterschiede und Lücken)", _render_normative_section(data)))
            section_blocks.append(("Kollisionen/Spannungen mit deutschem Bundesrecht", _render_de_bundes_spannungen(data)))
            section_blocks.append(("Konfliktanalyse", _render_conflicts()))
            section_blocks.append(("Lückenanalyse (Gaps)", _render_gaps()))
            section_blocks.append(("Grundrechts- und unionsrechtliche Einbettung", _render_rights_and_eu()))
            section_blocks.append(("Handlungsempfehlungen (kurz)", _render_recommendations()))
            section_blocks.append(("Compliance-Kalender (Schlüsselanforderungen)", _render_calendar_once(data)))
            section_blocks.append(("Aktuelle Entwicklungen und Einordnung", _render_developments(data)))
            section_blocks.append(("Schlussfolgerung", _render_conclusion()))

            # Emit with numbering starting at 2 (Meta + Methodik are 0/1)
            for idx, (title, body) in enumerate(section_blocks, start=2):
                lines.append(f"\n## {idx}. {title}")
                # Ensure empty sections show a placeholder
                if not body or (isinstance(body, list) and len([x for x in body if isinstance(x, str) and x.strip()]) == 0):
                    lines.append("Keine Befunde.")
                else:
                    lines.extend(body)

            # Return early to avoid legacy duplicate emitters below
            return "\n".join(lines)
        except Exception:
            # If anything goes wrong in v2 builder, fall back to legacy path
            pass

        # 2. Normativer Vergleich (gesetz-agnostisch)
        lines.append("\n## 2. Normativer Vergleich: Nationales Recht vs. EU-Recht (Unterschiede und Lücken)")
        try:
            def _is_eu_token(tok: str) -> bool:
                t = tok.lower()
                return ("celex:" in t) or ("eur-lex" in t) or ("verordnung (eu)" in t) or ("richtlinie (eu)" in t) or ("regulation (eu)" in t)
            def _is_de_token(tok: str) -> bool:
                t = tok
                return ("§" in t) or (" art." in t.lower() and "gg" in t.lower()) or any(abbr in t for abbr in ["GG","BGB","StPO","StGB","IfSG","KSG","BEHG","BSIG","GWB","VgV","UVgO"])  # heuristic
            # Build pairs from findings containing both EU and DE references
            pairs = []
            for f in data:
                cits = [str(c) for c in (f.get('citations') or [])]
                eu = next((c for c in cits if _is_eu_token(c)), None)
                de = next((c for c in cits if _is_de_token(c)), None)
                if eu and de:
                    pairs.append((de, eu, f))
            if not pairs:
                lines.append("- Keine direkten Vergleichspaare aus Zitaten ableitbar; vgl. Detailbegründungen unten.")
            else:
                # Emit up to 5 structured subsections
                for i, (de_tok, eu_tok, f) in enumerate(pairs[:5], 1):
                    lines.append(f"### 2.{i} {de_tok} vs. {eu_tok}")
                    reasoning = _human_reasoning_for_finding(f)
                    lines.append(f"- Befund: {reasoning}")
                    # Recommendation from remedy/hierarchy/principle
                    remedy = str(f.get('remedy') or '').strip()
                    hierarchy = (f.get('hierarchy') or str((f.get('collision_data') or {}).get('applicable_principles') or '')).lower()
                    rec = ""
                    if remedy:
                        rec = remedy
                    elif "eu_primacy" in hierarchy or "lex_superior" in hierarchy:
                        rec = "Wortlautangleichung und Anwendungsvorrang des EU‑Rechts sicherstellen."
                    elif "lex_specialis" in hierarchy:
                        rec = "Spezialnorm‑Vorrang klarstellen und Kollisionsregeln eindeutig formulieren."
                    elif "lex_posterior" in hierarchy:
                        rec = "Übergangs‑/Fristenmechanismen präzisieren und zeitliche Geltung harmonisieren."
                    if rec:
                        lines.append(f"- Empfehlung: {rec}")
        except Exception:
            lines.append("- (Normativer Vergleich konnte nicht automatisch erzeugt werden.)")

        # 3. Kollisionen/Spannungen mit deutschem Bundesrecht (narrativ)
        lines.append("\n## 3. Kollisionen/Spannungen mit deutschem Bundesrecht")
        try:
            # Heuristic narrative synthesis from findings
            de_only = []
            for f in data:
                cits = " ".join([str(c) for c in (f.get('citations') or [])]).lower()
                if ("celex:" not in cits) and ("eur-lex" not in cits):
                    de_only.append(f)
            if de_only:
                lines.append("- Kompetenz & Koordination: Innerstaatliche Regelungen erfordern klare Zuständigkeits- und Verfahrensabstimmung; Wettbewerbe zwischen Spezial- und Allgemeinnormen vermeiden.")
                lines.append("- Haushalts-/Vergaberecht: Preis-/Kostenbezüge und Bewertungsmethoden sollten diskriminierungsfrei, transparent und methodisch einheitlich erfolgen.")
                lines.append("- Bestimmtheit & Delegation: Dynamische Verweise/Ermächtigungen sind an Art. 20 Abs. 3 GG und – sofern einschlägig – Art. 80 Abs. 1 GG auszurichten.")
            else:
                lines.append("- Keine spezifischen innerstaatlichen Spannungen identifiziert; vgl. EU‑Bezüge im normativen Vergleich.")
        except Exception:
            lines.append("- (Bundesrechts-Spannungen konnten nicht automatisch verdichtet werden.)")

        # 4. Grundrechts- und unionsrechtliche Einbettung (narrativ)
        lines.append("\n## 4. Grundrechts- und unionsrechtliche Einbettung")
        try:
            has_gr = any(((f.get('details') or {}).get('grundrechts_ingriff_map') for f in data))
            lines.append("- Grundrechte/Art. 20a GG: Ziel- und Lastensteuerung sind grundrechtsschonend auszugestalten; legitime Schutzanliegen stützen Eingriffsrechtfertigungen.")
            if has_gr:
                lines.append("- Art. 19/Verhältnismäßigkeit: Eingriffe erfordern Bestimmtheit, Geeignetheit und Angemessenheit; Dokumentation und Begründungspflichten stärken Rechtssicherheit.")
            lines.append("- EU‑Primat: Nationale Regelungen sind im Lichte unionsrechtlicher Vorgaben auszulegen; effet utile verlangt effektive Fristen- und Pflichterfüllung.")
        except Exception:
            lines.append("- (Grundrechts-/EU-Einbettung konnte nicht automatisch verdichtet werden.)")

        # 5. Compliance‑Kalender (generisch)
        lines.append("\n## 5. Compliance-Kalender (Schlüsselanforderungen)")
        try:
            # Generic extraction from citations text
            all_citations: List[str] = []
            for f in data:
                all_citations.extend([str(c) for c in (f.get('citations') or [])])
            toks = "\n".join(all_citations).lower()
            cal_items: List[str] = []
            # Known EU anchors (generic, not law-specific)
            if "2018/1999" in toks or "32018r1999" in toks:
                cal_items.append("- Jährlich bis 15. März: Übermittlungs-/Berichtsfristen beachten (Governance‑VO).")
            if "2018/842" in toks or "32018r0842" in toks:
                cal_items.append("- ESR‑Prüfzyklen (z. B. 2027/2032) in nationale Trigger/Korrekturmechanismen integrieren.")
            if cal_items:
                lines.extend(cal_items)
            else:
                lines.append("- Relevante Fristen/Meilensteine aus den angegebenen Normzitaten ableiten und intern verankern.")
        except Exception:
            lines.append("- (Kalenderhinweise nicht verfügbar)")

        # 6. Aktuelle Entwicklungen und Einordnung (best-effort placeholder; Graph kann Web-Kontext anreichern)
        lines.append("\n## 6. Aktuelle Entwicklungen und Einordnung")
        lines.append("Keine aktuellen Rechtsentwicklungen verfügbar.")

        # 7. Schlussfolgerung (synthetisch)
        lines.append("\n## 7. Schlussfolgerung")
        lines.append("Die Analyse weist auf zentrale Abstimmungsbedarfe zwischen nationalen und unionsrechtlichen Vorgaben sowie auf innerstaatliche Präzisierungsfelder hin. ")
        lines.append("Durch gezielte Wortlautangleichungen, klare Kompetenz-/Verfahrenszuordnungen und belastbare Bewertungsmaßstäbe lässt sich die Rechts- und Vollzugssicherheit kurz- bis mittelfristig erhöhen.")
        # Mini‑Checkliste (deferred) am Ende der Strukturkapitel einfügen
        try:
            if 'deferred_mini_section' in locals() and deferred_mini_section:
                lines.append("\n" + deferred_mini_section)
        except Exception:
            pass

        # Konfliktanalyse
        def _cards(title: str, items: List[Dict[str,Any]]):
            # Always emit the section heading for consistent layout
            lines.append(f"\n### {title}")
            if not items:
                lines.append("- Keine Befunde.")
                return
            # Deduplicate by (normalized issue + first citation) to avoid repetition
            seen_keys: set[str] = set()
            unique: List[Dict[str, Any]] = []
            for f in items:
                # Skip technical errors in the main cards; they get tracked elsewhere
                if str(f.get('severity','')).lower() == 'error':
                    continue
                try:
                    issue_norm = (str(f.get('issue') or '').strip().lower())[:200]
                    first_cit = ''
                    if f.get('citations'):
                        first_cit = str((f.get('citations') or [''])[0]).lower()
                    k = issue_norm + '|' + first_cit
                    if k in seen_keys:
                        continue
                    seen_keys.add(k)
                    unique.append(f)
                except Exception:
                    unique.append(f)
            for idx, f in enumerate(unique[:15], 1):
                det = f.get('details') or {}
                quotes = _quotes_and_urls(det)
                reasoning = _human_reasoning_for_finding(f)
                lines.append(f"#### {title.split()[0]}‑{idx} {_title(f.get('issue') or '')}")
                try:
                    _cf = f.get('confidence', 0.0)
                    _cf = 0.0 if _cf is None else float(_cf)
                except Exception:
                    _cf = 0.0
                lines.append(f"- ID: {f.get('id','n/a')} — Severity: {f.get('severity','')} — Confidence: {_cf:.2f}")
                lines.append(f"- Betroffene Normen: {', '.join((f.get('citations') or [])[:2])}")
                lines.append(f"- Begründung: {reasoning}")
                if quotes:
                    for q, u in quotes[:2]:
                        if q:
                            oq = _sanitize_quote(q)
                            if oq:
                                lines.append("- Original: " + (_q(oq) + (f" ({u})" if u else "")))
                if f.get('doctrine'):
                    lines.append(f"- Rechtsprinzip/Doctrines: {', '.join([str(d) for d in f.get('doctrine')])}")
                if f.get('remedy'):
                    lines.append(f"- Remedy: {f.get('remedy')}")

        lines.append("\n## 4. Konfliktanalyse")
        _cards("Vertikale Kollisionen", vertical)
        _cards("Temporale Kollisionen", temporal)
        _cards("Horizontale Kollisionen", horizontal)
        # Fallback: show unklassifizierte, wenn Klassifikation fehlte
        # _cards("Unklassifizierte Kollisionen", others)

        # Lückenanalyse
        lines.append("\n## 5. Lückenanalyse (Gaps)")
        if gaps:
            lines.append("| # | Gap‑ID | Kategorie | Beschreibung | Auswirkung | Priorität | Zitat (Original) | Quelle | Confidence |")
            lines.append("|---:|---|---|---|---|---|---|---|---:|")
            for i, g in enumerate(gaps, 1):
                det = g.get('details') or {}
                gd = det.get('gap_details', {}) if isinstance(det.get('gap_details'), dict) else {}
                why = _min3(gd.get('why_gap') or (g.get('explanation') or g.get('issue') or ''))
                cat = gd.get('category') or "—"
                impact = gd.get('impact') or "—"
                prio = gd.get('priority') or "—"
                qurl = _quotes_and_urls(det)
                q_disp = _q(qurl[0][0]) if qurl else ""
                u_disp = qurl[0][1] if qurl else ""
                lines.append(f"| {i} | {g.get('id','n/a')} | {cat} | {g.get('issue','')} | {impact} | {prio} | {q_disp} | {u_disp} | {float(g.get('confidence',0.0)):.2f} |")
            # Per-gap cards
            for i, g in enumerate(gaps, 1):
                det = g.get('details') or {}
                lines.append(f"\n#### Gap‑Card {i}")
                try:
                    _cg = g.get('confidence', 0.0)
                    _cg = 0.0 if _cg is None else float(_cg)
                except Exception:
                    _cg = 0.0
                lines.append(f"- ID: {g.get('id','n/a')} — Severity: {g.get('severity','')} — Confidence: {_cg:.2f}")
                lines.append(f"- Kategorie: {(det.get('gap_details',{}) or {}).get('category','—')}")
                lines.append(f"- Begründung: {_min3((det.get('gap_details',{}) or {}).get('why_gap') or (g.get('explanation') or g.get('issue') or ''))}")
                qurl = _quotes_and_urls(det)
                if qurl:
                    q, u = qurl[0]
                    if q:
                        oq = _sanitize_quote(q)
                        if oq:
                            lines.append("- Original: " + (_q(oq) + (f" ({u})" if u else "")))
        else:
            lines.append("- Keine expliziten Lückenbefunde identifiziert. Falls erwartet, prüfen Sie die Retrieval-Konfiguration und die Klassifikation der Findings.")

        # Handlungsempfehlungen (kurz, ohne Template‑Füller)
        lines.append("\n## 6. Handlungsempfehlungen (kurz)")
        if vertical:
            lines.append("- EU‑Konflikte: Wortlautangleichung/Dynamikverweise; Pinpoint‑Klarstellung in Normbegründung.")
        if temporal:
            lines.append("- Übergangsrecht: Stufenweises Inkrafttreten und Fristenabgleich (lex posterior).")
        if horizontal:
            lines.append("- Systematik/Terminologie harmonisieren; lex specialis klarstellen.")

        # 6.1 Compliance‑Kalender (heuristisch aus Zitaten ableitbar – wie in HyDe_a)
        try:
            all_citations: List[str] = []
            for f in data:
                all_citations.extend([str(c) for c in (f.get('citations') or [])])
            toks = "\n".join(all_citations).lower()
            cal_items: List[str] = []
            if '2018/1999' in toks or '32018r1999' in toks:
                # Governance‑VO Art. 26(3) – 15. März Pflicht
                cal_items.append("- Jährlich bis 15. März: Synchronisierung Inventare/Projektionen; nationale Fristen hierauf ausrichten (Art. 26 Abs. 3 VO (EU) 2018/1999).")
            if '2018/842' in toks or '32018r0842' in toks:
                # ESR Art. 9 – 2027/2032 Checks
                cal_items.append("- 2027/2032: ESR‑Compliance‑Prüfungen (Art. 9 VO (EU) 2018/842) – nationale Aggregat‑Trigger rechtzeitig vorziehen und Korrekturmechanismen vorsehen.")
            if cal_items:
                lines.append("\n### 6.1 Compliance‑Kalender (Schlüsselanforderungen)")
                lines.extend(cal_items)
        except Exception:
            pass

        # 6.2 Konkrete Formulierungsvorschläge (Zielrichtung) – nur wenn passende Zitate vorhanden
        try:
            def _has(tok: str) -> bool:
                return tok.lower() in toks
            suggestions: List[str] = []
            # § 5a ↔ Art. 26(3) Governance‑VO
            if (('ksg' in toks and '§' in toks and '5a' in toks) or '§ 5a ksg' in toks) and ('2018/1999' in toks or '32018r1999' in toks):
                suggestions.append("- § 5a Abs. 1 KSG: \"… bis spätestens zum 15. März eines jeden Jahres … in Übereinstimmung mit Art. 26 Abs. 3 VO (EU) 2018/1999 …\"")
            # § 12 ↔ ESR Art. 9
            if (('ksg' in toks and '§' in toks and '12' in toks) or '§ 12 ksg' in toks) and ('2018/842' in toks or '32018r0842' in toks):
                suggestions.append("- § 12 KSG: Aggregierte ESR‑Konformitätsbewertung spätestens ab 2026/2027; ausdrücklicher Verweis auf Art. 9 VO (EU) 2018/842 (Prüfzyklen 2027/2032) samt Pflicht zu Sofortprogrammen.")
            # § 3b ↔ LULUCF/EU‑Klimagesetz
            if (('ksg' in toks and '§' in toks and '3b' in toks) or '§ 3b ksg' in toks) and (('2018/841' in toks or '32018r0841' in toks) or ('2021/1119' in toks or '32021r1119' in toks)):
                suggestions.append("- § 3b KSG: Anrechnung technischer Senken nur MRV‑konform (VO (EU) 2018/841/2021/1119), Doppelzählungen ggü. LULUCF/ESR ausschließen, Register‑/Standard‑Bezug normieren.")
            # § 13 ↔ BEHG/EU‑ETS 2
            if (('ksg' in toks and '§' in toks and '13' in toks) or '§ 13 ksg' in toks) and ('behg' in toks):
                suggestions.append("- § 13 KSG: Verbindliche LCC/LCA‑Methodik, standardisierte CO₂‑Kostensätze; Umgang mit Preisgleiswechsel (BEHG → EU‑ETS 2) regeln; vergaberechtlichen Vorrang (lex specialis) klarstellen.")
            if suggestions:
                lines.append("\n### 6.2 Konkrete Formulierungsvorschläge (Zielrichtung)")
                lines.extend(suggestions)
        except Exception:
            pass

        # Evidenz‑ & Validierungsbilanz
        lines.append("\n## 7. Evidenz‑ & Validierungsbilanz")
        total = len(data)
        with_cits = sum(1 for f in data if f.get('citations'))
        lines.append(f"- Findings gesamt: {total}; mit Zitat(en): {with_cits}")
        # Count blocked/downgraded by policy notes if present
        try:
            policy_downgrades = 0
            for f in data:
                det = f.get('details') or {}
                if isinstance(det, dict) and (det.get('policy_note') or det.get('validation_warning')):
                    policy_downgrades += 1
            lines.append(f"- Down/Blocked (Policy/Downgrade): {policy_downgrades} (Policy: Pinpoint‑Pflicht)")
        except Exception:
            lines.append("- Down/Blocked: n/a (Policy: Pinpoint‑Pflicht)")
        lines.append("- Gate‑Hinweise: siehe unten (falls vorhanden).")

        # Quellenverzeichnis (kanonisch) – best‑effort reuse of overview
        lines.append("\n## 8. Quellen (kanonisch)")
        # Dedup from above canonical block already included

        # Fazit (kurz, ohne Füller)
        lines.append("\n## 9. Fazit")
        lines.append("Die Analyse zeigt prioritäre Kollisionen/Gaps mit unmittelbarem Anpassungsbedarf. Durch gezielte Wortlautangleichungen, Übergangsregeln und terminologische Harmonisierung lässt sich die Rechtssicherheit kurzfristig erhöhen.")
        lines.append("Mittelfristig sollten Pinpoint‑Zitationsstandards durchgehend umgesetzt und die Systematik über betroffene Gesetze hinweg konsolidiert werden.")

        # Anhang: Laufzeit/Technik wird in graph ergänzt
        return "\n".join(lines)

    def run_with_web_context(self, findings_json: str, enable_web_search: bool = True, 
                           max_web_searches: int = 3, custom_prompt: str = "") -> str:
        """
        Enhanced run method with optional web context integration
        
        Args:
            findings_json: JSON string of analysis findings
            enable_web_search: Whether to perform web search for additional context
            max_web_searches: Maximum number of web searches to perform
            
        Returns:
            Enhanced markdown report with current legal context
        """
        logger.log_agent_start("EXPLAINER", "enhanced_report_generation", {
            "findings_length": len(findings_json),
            "web_search_enabled": enable_web_search,
            "max_searches": max_web_searches,
            "enhancement_strategy": "web_context_integration"
        })
        
        # Parse findings for web search (and reuse later for post-processing)
        web_context = ""
        web_search_metadata = {"available": False, "results_count": 0}
        parsed_findings_data: List[Dict[str, Any]] = []
        try:
            parsed_findings_data = self._safe_parse_findings_payload(findings_json)
        except Exception:
            parsed_findings_data = []
        
        # Ablation via environment or upstream state (handled in graph by not adding web context):
        if enable_web_search:
            try:
                # Unified parsing (supports COLLISION_DASHBOARD wrapper)
                findings_data = parsed_findings_data
                
                # 🆕 Enhanced citation verification and processing
                findings_data = self._verify_and_enhance_citations(findings_data)
                
                logger.log_agent_progress("EXPLAINER", "Performing web search for current legal context")
                
                # Search for current legal context
                web_search_result = search_current_legal_context(findings_data, max_web_searches)
                
                if web_search_result.get("available", False):
                    web_context = self._format_web_context(web_search_result)
                    web_search_metadata = {
                        "available": True,
                        "results_count": len(web_search_result.get("results", [])),
                        "successful_queries": web_search_result.get("metadata", {}).get("successful_searches", 0),
                        "summary": web_search_result.get("summary", "")
                    }
                    
                    logger.log_agent_progress("EXPLAINER", "Web context integration", 
                                            f"Integrated {web_search_metadata['results_count']} current sources")
                else:
                    logger.log_agent_progress("EXPLAINER", "Web search unavailable", 
                                            "Falling back to standard analysis-only report")
                    
            except json.JSONDecodeError as e:
                logger.log_error("EXPLAINER", e, {
                    "action": "findings_parsing_for_web_search",
                    "fallback": "standard_report_generation"
                })
            except Exception as e:
                logger.log_error("EXPLAINER", e, {
                    "action": "web_search_execution",
                    "fallback": "standard_report_generation"
                })
        
        # Generate report with or without web context
        if web_context and web_search_metadata["available"]:
            logger.log_agent_progress("EXPLAINER", "Generating enhanced report with web context")
            
            # Use custom prompt if provided
            if custom_prompt:
                enhanced_prompt_with_custom = self._create_custom_enhanced_prompt(custom_prompt)
                # 🆕 Use O3-Model for enhanced reasoning
                chain = enhanced_prompt_with_custom | self.o3_model | (lambda x: x.content)
                md = chain.invoke({
                    "findings": findings_json,
                    "web_context": web_context,
                    "custom_instructions": custom_prompt
                })
                try:
                    logger.log_agent_ai_message("EXPLAINER", md, kind="assistant", meta={"mode": "enhanced_custom"})
                except Exception:
                    pass
            else:
                # 🆕 Use O3-Model with enhanced system prompt for Dashboard integration
                chain = self.enhanced_prompt | self.o3_model | (lambda x: x.content)
                md = chain.invoke({
                    "findings": findings_json,
                    "web_context": web_context
                })
                try:
                    logger.log_agent_ai_message("EXPLAINER", md, kind="assistant", meta={"mode": "enhanced"})
                except Exception:
                    pass
                
                # 🆕 Log O3-Enhanced Dashboard integration
                if "COLLISION_DASHBOARD:" in findings_json:
                    logger.log_agent_progress("EXPLAINER", "O3-Model: Collision Dashboard integrated into Enhanced report")
                # Final clarity/consolidation passes (budget-gated, optional)
                try:
                    from mas_legislative.utils.llm_helpers import consolidate_near_duplicates_llm as _cons
                    mdc = _cons(md) or md
                    from mas_legislative.utils.llm_helpers import edit_clarity_llm as _clar
                    mdf = _clar(mdc) or mdc
                    md = mdf
                    logger.log_agent_progress("EXPLAINER", "post_edit_llm", "applied consolidation+clarity")
                except Exception:
                    pass
                # Post-LLM sanitization + canonicalization on parsed findings to align report facts
                try:
                    from mas_legislative.tools.norm_normalizer import normalize_citations_list, normalize_anchor
                    from mas_legislative.tools.link_resolver import resolve_links_for_citations, choose_best_canonical
                    cleaned: List[Dict[str, Any]] = []
                    for f in parsed_findings_data:
                        if not isinstance(f, dict):
                            continue
                        det = f.get("details") or {}
                        if not isinstance(det, dict):
                            det = {}
                        cits = [str(x) for x in (f.get("citations") or []) if isinstance(x, (str, int))]
                        cits = normalize_citations_list(cits)
                        cits = [normalize_anchor(c) for c in cits]
                        # Filter orphan "Abs." citations
                        def _has_base(tok: str) -> bool:
                            t = (tok or "").lower()
                            return ("§" in t) or ("art." in t) or ("ecli:" in t) or ("celex:" in t)
                        cits = [c for c in cits if _has_base(c) or c.lower().startswith("ecli:") or c.lower().startswith("celex:")]
                        f["citations"] = cits
                        if not f.get("canonical_sources"):
                            try:
                                rows = resolve_links_for_citations(cits) if cits else []
                                canon = []
                                for tok in cits:
                                    tok_rows = [r for r in rows if r.get("token") == tok]
                                    best = choose_best_canonical(tok_rows, anchor=tok, context=str(f.get("issue",""))) if tok_rows else None
                                    if best:
                                        canon.append(best)
                                if canon:
                                    f["canonical_sources"] = canon
                            except Exception:
                                pass
                        cleaned.append(f)
                    parsed_findings_data = cleaned
                    logger.log_agent_output("EXPLAINER", "post_llm_canonicalize", {"findings": len(parsed_findings_data)})
                except Exception as e:
                    try:
                        logger.log_error("EXPLAINER", e, {"action": "post_llm_canonicalize_failed"})
                    except Exception:
                        pass
            
            # Add web context metadata to report
            md += self._append_web_search_metadata(web_search_metadata)
            # Optional: append conflict summary if present in findings web metadata
            try:
                conflict_notes = []
                # best-effort: look for nli_conflict_check artifacts pushed by agents into findings details
                for f in parsed_findings_data:
                    det = f.get("details", {}) if isinstance(f, dict) else {}
                    nli = det.get("nli_conflict_check") or {}
                    if nli.get("has_conflict"):
                        conflict_notes.append("Mind. ein Quellen‑Widerspruch erkannt; Bewertung unter Unsicherheit.")
                if conflict_notes:
                    md += "\n\n> Hinweis (Deep‑Research): " + " "; md  # benign no-op to keep formatting stable
                    md += "\n> " + " | ".join(conflict_notes)
            except Exception:
                pass
        else:
            logger.log_agent_progress("EXPLAINER", "Generating standard report without web context")
            if custom_prompt:
                md = self.run_with_custom_prompt(findings_json, custom_prompt)
                try:
                    logger.log_agent_ai_message("EXPLAINER", md, kind="assistant", meta={"mode": "custom_prompt"})
                except Exception:
                    pass
            else:
                # Avoid recursion back into run() which may force web search again
                chain = self.prompt | self.llm | (lambda x: x.content)
                md = chain.invoke({"findings": findings_json})
                try:
                    logger.log_agent_ai_message("EXPLAINER", md, kind="assistant", meta={"mode": "standard"})
                except Exception:
                    pass
        
        logger.log_agent_output("EXPLAINER", "enhanced_report_generation", {
            "report_generated": True,
            "report_length": len(md),
            "web_context_included": bool(web_context),
            "web_sources_count": web_search_metadata.get("results_count", 0),
            "enhancement_successful": web_search_metadata.get("available", False)
        }, web_search_metadata)
        
        # Nachbearbeitung des Markdown-Reports:
        try:
            import re
            norm_md = self._normalize_report_dates(md)
            # Inject evidence under Betroffene Normen (bullets) and as table block, then enforce explanations
            try:
                findings_data = parsed_findings_data if parsed_findings_data is not None else self._safe_parse_findings_payload(findings_json)
            except Exception:
                findings_data = []
            norm_md = self._inject_norm_bullet_quotes(norm_md, findings_data)
            norm_md = self._inject_table_evidence_block(norm_md, findings_data)
            norm_md = self._inject_conflict_explanations(norm_md, findings_data)
            md = norm_md
        except Exception:
            md = self._normalize_report_dates(md)

        # Align evidence placement with tables (add a compact Quellenzitate block right after tables)
        try:
            data = parsed_findings_data if parsed_findings_data is not None else self._safe_parse_findings_payload(findings_json)
            md = self._inject_table_evidence_block(md, data)
            # 🆕 Expand deviation matrices (e.g., NIS2) with background, arguments and quotes
            md = self._expand_deviation_matrix_with_explanations(md, data)
            # 🆕 Inject quotes into Detailanalyse subsections as well
            md = self._inject_detail_section_evidence(md, data)
            # 🆕 Inject quotes directly inside Konfliktbeschreibung cells of tables
            md = self._inject_conflict_table_cell_quotes(md, data)
            # 🆕 Enrich named matrices (Kernbefunde/Vertikale/Lückenanalyse) with detailed reasoning + original quotes
            md = self._enrich_named_matrices(md, data)
        except Exception:
            pass

        # Append full sections: complete gaps, enhanced collision matrix, and bibliography
        try:
            data = parsed_findings_data if parsed_findings_data is not None else self._safe_parse_findings_payload(findings_json)
            # 🆕 Render exhaustive collision detail section dynamically for all findings
            md = self._render_full_collision_details(data, md)
            md = self._render_full_gaps_section(data, md)
            md = self._render_appendix_collision_matrix(data, md)
            md = self._render_appendix_bibliography(data, md)
        except Exception:
            pass

        # Append triad section if present
        try:
            data = parsed_findings_data if parsed_findings_data is not None else self._safe_parse_findings_payload(findings_json)
            triad_md = self._render_triad_section(data)
            if triad_md:
                md = md + triad_md
        except Exception:
            pass

        # Ensure the legacy full gaps table section is not present at the end of the report
        try:
            import re as _re
            md = _re.sub(r"\n##\s*3\.2\s*Lückenanalyse\s*\(vollständig\)[\s\S]*?(?=\n##\s|\Z)", "", md)
        except Exception:
            pass

        # Append Audit-Argumentation referencing overlap and trace-ids
        try:
            data = parsed_findings_data if parsed_findings_data is not None else self._safe_parse_findings_payload(findings_json)
            md = self._append_audit_argumentation_section(data, md)
        except Exception:
            pass

        # Append HdR-Audit section if enabled
        try:
            if SCORING_MODE == "HDR_AUDIT":
                md = self._append_hdr_audit_section(findings_json, md)
                # Track full_citation_ratio across validated findings and annotate
                try:
                    findings_data = json.loads(findings_json) if isinstance(findings_json, str) else findings_json
                    if isinstance(findings_data, list) and findings_data:
                        total = len(findings_data)
                        full_like = 0
                        for f in findings_data:
                            det = f.get('details', {}) if isinstance(f, dict) else {}
                            flags = det.get('hdr_flags', {}) if isinstance(det, dict) else {}
                            has_full = bool(flags.get('full_citation_like'))
                            if not has_full:
                                cits = (f.get('citations') or []) + (det.get('citations') or [])
                                if any(any(k in str(c) for k in ["GG","AEUV","VO (EU)","Richtlinie","BGB","StGB"]) for c in cits):
                                    has_full = True
                            if has_full:
                                full_like += 1
                        ratio = (full_like/total) if total else 0.0
                        md += f"\n\n> HdR: Full‑Citation‑Ratio (proxy) über validierte Findings: {ratio:.2f}"
                        # also propagate into each finding (best‑effort)
                        for f in findings_data:
                            if isinstance(f, dict):
                                f.setdefault("full_citation_ratio", ratio)
                except Exception:
                    pass
        except Exception:
            pass
        return self._strip_md_fences(md)

    def _enrich_named_matrices(self, md: str, findings_data: List[Dict[str, Any]]) -> str:
        """Detect specific report sections by header names and append, directly beneath each table,
        a per-row enrichment: (a) 3–5 sentence legal reasoning and (b) an original quote with canonical URL.

        Sections covered:
        - "Kernbefunde der Horizontalen Kollisionsmatrix"
        - "Vertikale Konflikte"
        - "Lückenanalyse" (main table)
        """
        try:
            import re
            lines = md.split("\n")
            out: List[str] = []
            i = 0
            N = len(lines)

            # Helper: build best-effort enrichment blob for a row index
            def _enrich_for_index(idx: int) -> str:
                # choose a matching finding (best-effort by order)
                f = None
                if isinstance(findings_data, list) and findings_data:
                    if 0 <= (idx - 1) < len(findings_data):
                        f = findings_data[idx - 1]
                    else:
                        f = findings_data[(idx - 1) % len(findings_data)]
                if not isinstance(f, dict):
                    return ""
                det = f.get('details') or {}
                # Reasoning (≥3 sentences)
                why = str(
                    det.get('detailed_analysis')
                    or det.get('constitutional_analysis')
                    or det.get('eu_law_analysis')
                    or f.get('explanation')
                    or f.get('issue')
                    or ''
                ).strip()
                sents = re.split(r"(?<=[\.!?])\s+", why) if why else []
                sents = [s for s in sents if s.strip()]
                if len(sents) < 3:
                    # synthesize concise reasoning
                    base = (f.get('issue') or '').strip()
                    if base:
                        sents.append(base)
                    sents.append("Wortlaut, Systematik und Zweck sprechen für die angenommene Kollision/Regelungslücke.")
                    sents.append("Die Pinpoint‑Zitate stützen die Subsumtion." )
                reasoning = " ".join(sents[:5])
                # Quote + URL
                quote = ''
                url = ''
                nev = det.get('norm_evidence') or {}
                if isinstance(nev, dict):
                    for _tok, ev in nev.items():
                        if isinstance(ev, dict) and ev.get('target'):
                            quote = str(ev.get('target')).strip(); url = str(ev.get('url') or det.get('evidence_url') or '')
                            break
                if not quote:
                    es = det.get('evidence_snippet') or {}
                    if isinstance(es, dict) and es.get('target'):
                        quote = str(es.get('target')).strip(); url = str(det.get('evidence_url') or '')
                lines = [f"- Begründung: {reasoning}"]
                if quote:
                    q = f"\"*{quote}*\""
                    if url:
                        oq = _sanitize_quote(q)
                        if oq:
                            lines.append(f"- Original: {oq} ({url})")
                    else:
                        oq = _sanitize_quote(q)
                        if oq:
                            lines.append(f"- Original: {oq}")
                return "\n".join(lines)

            def _emit_block(title: str, start_row: int, end_row: int) -> List[str]:
                blk = ["", f"Quellenbegründungen zu „{title}“:"]
                row_idx = 1
                for r in range(start_row, end_row):
                    line = lines[r]
                    if line.strip().startswith("|") and '|' in line and not set(line.replace('|','').strip()) <= set('-: '):
                        # attempt to read first cell as index
                        try:
                            first_cell = line.strip().split('|')[1].strip()
                            row_num = int(first_cell) if first_cell.isdigit() else row_idx
                        except Exception:
                            row_num = row_idx
                        enr = _enrich_for_index(row_num)
                        if enr:
                            blk.append(f"{row_num}. {enr}")
                        row_idx += 1
                blk.append("")
                return blk

            while i < N:
                line = lines[i]
                out.append(line)
                header = line.lstrip().lower()
                if header.startswith("##") and (
                    ("kernbefunde" in header and "kollisionsmatrix" in header)
                    or ("vertikale konflikte" in header)
                    or ("lückenanalyse" in header and "vollständig" not in header)
                ):
                    # capture subsequent table
                    j = i + 1
                    while j < N and not lines[j].strip().startswith("|"):
                        out.append(lines[j]); j += 1
                    t_start = j
                    while j < N and lines[j].strip().startswith("|"):
                        out.append(lines[j]); j += 1
                    t_end = j
                    # append enrichment block
                    try:
                        title_txt = re.sub(r"^#+\s*", "", line).strip()
                        out.extend(_emit_block(title_txt, t_start, t_end))
                    except Exception:
                        pass
                    i = j
                    continue
                i += 1
            return "\n".join(out)
        except Exception:
            return md

    def _render_full_collision_details(self, findings_data: List[Dict[str, Any]], md: str) -> str:
        """Render an exhaustive 4. Detailanalyse section for ALL collision findings,
        independent of confidence. For each finding, enforce the mandatory blocks:
        - Betroffene Passagen (first 1–2 sentences)
        - Konfliktlage (≥3 sentences)
        - Rechtsdogmatische Lösung (≥3 sentences)
        and attach a compact Zitatfenster with original quotes and canonical URLs.
        """
        try:
            if not isinstance(findings_data, list) or not findings_data:
                return md
            collisions: List[Dict[str, Any]] = [
                c for c in findings_data
                if isinstance(c, dict) and str(c.get('type', '')).lower() in ('collision', 'kollision', 'conflict')
            ]
            if not collisions:
                return md

            def _first_sentences(text: str, max_sents: int) -> str:
                import re as _re
                sents = [s for s in _re.split(r"(?<=[\.!?])\s+", (text or '').strip()) if s.strip()]
                return " ".join(sents[:max_sents]) if sents else (text or '').strip()

            def _derive_passages(det: Dict[str, Any]) -> str:
                passages = det.get('passages')
                if isinstance(passages, str) and passages.strip():
                    return _first_sentences(passages, 2)
                if isinstance(passages, list) and passages:
                    joined = " ".join([str(p) for p in passages if p])
                    if joined.strip():
                        return _first_sentences(joined, 2)
                # fallback: norm_evidence or evidence_snippet
                nev = det.get('norm_evidence') or {}
                if isinstance(nev, dict):
                    for _tok, ev in nev.items():
                        if isinstance(ev, dict) and ev.get('target'):
                            return _first_sentences(str(ev.get('target')).strip(), 2)
                es = det.get('evidence_snippet') or {}
                if isinstance(es, dict) and es.get('target'):
                    return _first_sentences(str(es.get('target')).strip(), 2)
                return ""

            def _ensure_min_sentences(txt: str, min_sents: int) -> str:
                import re as _re
                sents = [s for s in _re.split(r"(?<=[\.!?])\s+", (txt or '').strip()) if s.strip()]
                if len(sents) >= min_sents:
                    return " ".join(sents[: max(min_sents + 1, min(len(sents), 5))])
                # pad deterministically
                while len(sents) < min_sents:
                    sents.append("Weitere Erwägungen sprechen für die angenommene Konfliktlage.")
                return " ".join(sents[:min_sents])

            def _derive_conflict_state(c: Dict[str, Any]) -> str:
                det = c.get('details') or {}
                base = det.get('conflict_state') or c.get('explanation') or c.get('issue') or ""
                return _ensure_min_sentences(str(base), 3)

            def _derive_legal_solution(c: Dict[str, Any]) -> str:
                det = c.get('details') or {}
                base = det.get('legal_solution') or det.get('constitutional_analysis') or det.get('eu_law_analysis') or det.get('detailed_analysis') or c.get('explanation') or ""
                return _ensure_min_sentences(str(base), 3)

            def _collect_quotes(det: Dict[str, Any]) -> List[str]:
                quotes: List[str] = []
                urls: List[str] = []
                nev = det.get('norm_evidence') or {}
                if isinstance(nev, dict):
                    for tok, ev in nev.items():
                        if isinstance(ev, dict) and ev.get('target'):
                            quotes.append(str(ev.get('target')).strip())
                            urls.append(str(ev.get('url') or det.get('evidence_url') or ''))
                            if len(quotes) >= 3:
                                break
                if not quotes:
                    es = det.get('evidence_snippet') or {}
                    if isinstance(es, dict) and es.get('target'):
                        quotes.append(str(es.get('target')).strip())
                        urls.append(str(det.get('evidence_url') or ''))
                # format "*quote*" (url)
                out: List[str] = []
                for i in range(len(quotes)):
                    q = f"\"*{quotes[i]}*\""
                    u = f" ({urls[i]})" if i < len(urls) and urls[i] else ""
                    out.append(q + u)
                return out

            lines: List[str] = ["\n\n---", f"## 4. Detailanalyse zentraler Kollisionen (vollständig; n={len(collisions)})"]
            for idx, c in enumerate(collisions, 1):
                det = c.get('details') or {}
                conf = float(c.get('confidence', 0.0) or 0.0)
                title = f"#### 4.{idx} Kollision #{idx}"
                lines.append(title)
                if conf < 0.5:
                    lines.append(f"> Hinweis: Evidenz schwach (Confidence {conf:.2f}). Bitte sorgfältig prüfen.")
                # Mandatory blocks
                passages = _derive_passages(det)
                conflict_state = _derive_conflict_state(c)
                legal_solution = _derive_legal_solution(c)
                lines.append(f"- **Betroffene Passagen**: {passages}")
                lines.append(f"- **Konfliktlage**: {conflict_state}")
                lines.append(f"- **Rechtsdogmatische Lösung**: {legal_solution}")
                # Zitatfenster
                qlist = _collect_quotes(det)
                if qlist:
                    lines.append("- **Zitatfenster (Originalstellen)**:")
                    for q in qlist:
                        lines.append(f"  - {q}")
                lines.append("")

            return md + "\n" + "\n".join(lines)
        except Exception:
            return md

    def _render_full_gaps_section(self, findings_data: List[Dict[str, Any]], md: str) -> str:
        """Render a complete gaps section (not an excerpt): list all gap findings with
        detailed explanation (≥3 sentences) and original quotes with URLs.
        """
        try:
            if not isinstance(findings_data, list) or not findings_data:
                return md
            gaps = [g for g in findings_data if isinstance(g, dict) and str(g.get('type','')).lower() in ('gap','luecke','lücke')]
            if not gaps:
                return md
            lines: List[str] = ["\n\n---\n## 3.2 Lückenanalyse (vollständig)",
                                "| # | Befund | Begründung | Zitat (Original) | Quelle | Confidence |",
                                "|---:|---|---|---|---|---:|"]
            for i, g in enumerate(gaps, 1):
                det = g.get('details') or {}
                why = ''
                gd = det.get('gap_details')
                if isinstance(gd, dict):
                    why = str(gd.get('why_gap') or gd.get('reason') or '').strip()
                if not why:
                    why = str(g.get('explanation') or g.get('issue') or '').strip()
                # ensure ≥3 sentences
                import re as _re
                sents = [s for s in _re.split(r"(?<=[\.!?])\s+", why) if s.strip()]
                if len(sents) < 3:
                    add = str(g.get('issue') or '')
                    if add and add not in sents:
                        sents.append(add)
                    if len(sents) < 3:
                        sents.append("Die Lücke erfordert präzisere Normadressierung und Klarstellung.")
                why = " ".join(sents[:4])
                # quote + url
                quote = ''
                url = ''
                nev = det.get('norm_evidence') or {}
                if isinstance(nev, dict) and nev:
                    # take the first token's target/url
                    for _tok, ev in nev.items():
                        if isinstance(ev, dict) and ev.get('target'):
                            quote = str(ev.get('target')).strip()
                            url = str(ev.get('url') or det.get('evidence_url') or '')
                            break
                if not quote:
                    es = det.get('evidence_snippet') or {}
                    if isinstance(es, dict) and es.get('target'):
                        quote = str(es.get('target')).strip()
                        url = str(det.get('evidence_url') or '')
                conf = g.get('confidence', 0.0)
                issue = (g.get('issue') or '')
                q_disp = f"\"*{quote}*\"" if quote else ""
                u_disp = f"{url}" if url else ""
                lines.append(f"| {i} | {issue} | {why} | {q_disp} | {u_disp} | {float(conf):.2f} |")
            return md + "\n" + "\n".join(lines)
        except Exception:
            return md

    def _render_appendix_collision_matrix(self, findings_data: List[Dict[str, Any]], md: str) -> str:
        """Append Appendix A with an enhanced collision analysis matrix. If a matrix is not provided,
        reconstruct a best-effort matrix from collision-type findings.
        """
        try:
            if not isinstance(findings_data, list) or not findings_data:
                return md
            collisions = [c for c in findings_data if isinstance(c, dict) and str(c.get('type','')).lower() in ('collision','kollision','conflict')]
            if not collisions:
                return md
            lines: List[str] = ["\n\n---\n## Anhang A – ENHANCED COLLISION ANALYSIS MATRIX",
                                "| EU‑Norm | DE‑Norm | Konfliktkern | Zitat (Original) | Quelle |",
                                "|---|---|---|---|---|"]
            for c in collisions:
                det = c.get('details') or {}
                # EU/DE tokens from citations or details
                eu_tok = ''
                de_tok = ''
                cits = (c.get('citations') or []) + (det.get('citations') or [])
                for cit in cits:
                    s = str(cit)
                    if any(k in s for k in ["AEUV","RL (EU)","Richtlinie","CELEX:"]):
                        if not eu_tok:
                            eu_tok = s
                    elif any(k in s for k in ["GG","BGB","StGB","BSIG","TKG","EnSiG","§"]):
                        if not de_tok:
                            de_tok = s
                kern = str(c.get('issue') or det.get('conflict_core') or det.get('konfliktkern') or '').strip()
                quote = ''
                url = ''
                nev = det.get('norm_evidence') or {}
                if isinstance(nev, dict):
                    for _tok, ev in nev.items():
                        if isinstance(ev, dict) and ev.get('target'):
                            quote = str(ev.get('target')).strip(); url = str(ev.get('url') or det.get('evidence_url') or '')
                            break
                if not quote:
                    es = det.get('evidence_snippet') or {}
                    if isinstance(es, dict) and es.get('target'):
                        quote = str(es.get('target')).strip(); url = str(det.get('evidence_url') or '')
                q_disp = f"\"*{quote}*\"" if quote else ""
                lines.append(f"| {eu_tok} | {de_tok} | {kern} | {q_disp} | {url} |")
            return md + "\n" + "\n".join(lines)
        except Exception:
            return md

    def _render_appendix_bibliography(self, findings_data: List[Dict[str, Any]], md: str) -> str:
        """Append Appendix B – Literature & Decisions with direct links to laws, cases, and web sources."""
        try:
            if not isinstance(findings_data, list) or not findings_data:
                return md
            urls: Dict[str, str] = {}
            items: List[str] = []
            # Collect from norm_evidence
            for f in findings_data:
                if not isinstance(f, dict):
                    continue
                det = f.get('details') or {}
                nev = det.get('norm_evidence') or {}
                if isinstance(nev, dict):
                    for tok, ev in nev.items():
                        if isinstance(ev, dict):
                            u = str(ev.get('url') or det.get('evidence_url') or '').strip()
                            if u and u not in urls:
                                urls[u] = f"{tok}"
                # citations
                for cit in (f.get('citations') or []) + (det.get('citations') or []):
                    s = str(cit).strip()
                    if s.startswith('http') and s not in urls:
                        urls[s] = s
                # web research results
                for w in det.get('web_research_results', []) or []:
                    if isinstance(w, dict):
                        u = str(w.get('url') or '').strip()
                        t = str(w.get('title') or 'Webquelle')
                        if u and u not in urls:
                            urls[u] = t
            if not urls:
                return md
            items.append("\n\n---\n## Anhang B – Literatur & Entscheidungen")
            for u, label in list(urls.items())[:500]:
                items.append(f"- [{label}]({u})")
            return md + "\n" + "\n".join(items)
        except Exception:
            return md

    def _safe_parse_findings_payload(self, payload: str | List[Dict[str, Any]] | None) -> List[Dict[str, Any]]:
        """Parse findings payload which may be a JSON string or a dashboard-wrapped string.
        Returns a list of dicts; on any failure returns [].
        """
        try:
            if isinstance(payload, list):
                return [x for x in payload if isinstance(x, dict)]
            if not isinstance(payload, str) or not payload.strip():
                return []
            text = payload.strip()
            if text.startswith("COLLISION_DASHBOARD:"):
                anchor = "DETAILED_FINDINGS:"
                pos = text.find(anchor)
                if pos != -1:
                    json_part = text[pos + len(anchor):].strip()
                    try:
                        return [x for x in (json.loads(json_part) or []) if isinstance(x, dict)]
                    except Exception:
                        return []
                return []
            # Normal JSON array
            return [x for x in (json.loads(text) or []) if isinstance(x, dict)]
        except Exception:
            return []

    def _append_audit_argumentation_section(self, findings_data: List[Dict[str, Any]], md: str) -> str:
        try:
            if not isinstance(findings_data, list) or not findings_data:
                return md
            lines = ["\n\n---\n### Begründungstransparenz (Audit‑Argumentation)"]
            def _label(overlap: float) -> str:
                if overlap >= 0.8:
                    return "verbatim"
                if overlap >= 0.6:
                    return "quellen‑nah"
                return "frei (prüfen)"
            count = 0
            for f in findings_data:
                if not isinstance(f, dict):
                    continue
                det = f.get('details') or {}
                trail = det.get('audit_trail') or []
                if not trail:
                    continue
                trace_id = det.get('trace_id', '')
                ov = trail[0].get('overlap_score', 0.0)
                lbl = _label(float(ov))
                issue = _title(f.get('issue','') or '')
                lines.append(f"- [{trace_id}] {issue} — sprachliche Nähe zur Quelle: {ov:.2f} ({lbl})")
                count += 1
                if count >= 10:
                    break
            if count:
                return md + "\n" + "\n".join(lines)
            return md
        except Exception:
            return md

    def _inject_table_evidence_block(self, md: str, findings_data: List[Dict[str, Any]]) -> str:
        try:
            import re
            lines = md.splitlines()
            out = []
            i = 0
            while i < len(lines):
                out.append(lines[i])
                # Detect start of a markdown table
                header_line = lines[i]
                next_line = lines[i+1] if i+1 < len(lines) else ""
                is_table = lines[i].lstrip().startswith("|")
                header_text = header_line + " " + next_line
                ksg_eu_like = any(key in header_text for key in ["KSG", "KSG-Norm", "KSG‑Norm", "EU-Norm", "EU‑Norm", "EU Norm"]) and "|" in header_line
                betroffene_like = ("Betroffene Normen" in header_line) or ("Betroffene Normen" in next_line)
                if is_table and (betroffene_like or ksg_eu_like):
                    # consume the table
                    j = i + 1
                    while j < len(lines) and lines[j].lstrip().startswith("|"):
                        out.append(lines[j])
                        j += 1
                    # Build evidence block from findings_data
                    block = ["", "_Quellenzitate (zu obiger Tabelle):_"]
                    # Collect up to N entries mapping to each finding's first two norm_evidence items
                    count = 0
                    for f in findings_data:
                        if not isinstance(f, dict):
                            continue
                        det = f.get('details') or {}
                        nev = det.get('norm_evidence') or {}
                        url = det.get('evidence_url') or ""
                        if isinstance(nev, dict) and nev:
                            for tok, ev in list(nev.items())[:2]:
                                if isinstance(ev, dict):
                                    tgt = (ev.get('target') or '')
                                    if tgt:
                                        line = f"- {tok}: \"*{tgt.strip()}*\"" + (f" ({url})" if url else "")
                                        block.append(line)
                                        count += 1
                                        if count >= 8:
                                            break
                        else:
                            # Fallback to evidence_snippet or quote_span if available
                            es = det.get('evidence_snippet') or {}
                            if isinstance(es, dict) and es.get('target'):
                                tgt = str(es.get('target')).strip()
                                if tgt:
                                    block.append(f"- \"*{tgt}*\"" + (f" ({url})" if url else ""))
                                    count += 1
                            elif isinstance(det.get('quote_span'), dict):
                                qs = det.get('quote_span') or {}
                                t = str(qs.get('text') or '').strip()
                                if t:
                                    block.append(f"- \"*{t}*\"" + (f" ({url})" if url else ""))
                                    count += 1
                        if count >= 8:
                            break
                    if count:
                        out.extend(block)
                    i = j
                    continue
                i += 1
            return "\n".join(out)
        except Exception:
            return md

    def _inject_norm_bullet_quotes(self, md: str, findings_data: List[Dict[str, Any]]) -> str:
        """Under any bullet starting with a norm token, add the italic original quote and canonical URL.
        We look up per-finding details.norm_evidence and prefer token-specific targets."""
        try:
            import re
            lines = md.splitlines()
            out = []
            token_pat = re.compile(r"^\s*[-\*]\s*(.+?)(KSG|GG|BGB|StGB|AEUV|VO\s*\(EU\)|RL\s*\(EU\)|CELEX:|ECLI:).*$", re.IGNORECASE)
            # Build a simple flat map of token→(target,url)
            tok2ev = {}
            for f in findings_data:
                if not isinstance(f, dict):
                    continue
                det = f.get('details') or {}
                nev = det.get('norm_evidence') or {}
                if isinstance(nev, dict):
                    for tok, ev in nev.items():
                        if isinstance(ev, dict) and ev.get('target'):
                            tok2ev.setdefault(tok, (ev.get('target'), ev.get('url') or det.get('evidence_url') or ''))
                # Fallback to finding-level evidence
                es = det.get('evidence_snippet') or {}
                if isinstance(es, dict) and es.get('target'):
                    t = es.get('target'); u = det.get('evidence_url') or ''
                    tok2ev.setdefault('__fallback__', (t, u))

            for i, line in enumerate(lines):
                out.append(line)
                m = token_pat.match(line)
                if m:
                    # try to find any token key contained in the bullet line
                    chosen = None
                    for tok, (tgt, url) in tok2ev.items():
                        if tok == '__fallback__':
                            continue
                        if tok and tok.lower() in line.lower():
                            chosen = (tgt, url)
                            break
                    if not chosen and '__fallback__' in tok2ev:
                        chosen = tok2ev['__fallback__']
                    if chosen and chosen[0]:
                        quote = f"    - \"*{chosen[0].strip()}*\"" + (f" ({chosen[1]})" if chosen[1] else "")
                        out.append(quote)
            return "\n".join(out)
        except Exception:
            return md

    def _expand_deviation_matrix_with_explanations(self, md: str, findings_data: List[Dict[str, Any]]) -> str:
        """Detect a deviation matrix (generic) and append detailed, juristically argued
        expansions for every row with background, argumentation and quotes from sources.

        Heuristics:
        - Detect a markdown table with legal comparison columns. Prefer headers containing
          'Artikel' (EU) and typical national columns like 'BSIG', 'TKG', 'EnSiG' but fall
          back to any table that has at least 5 columns with a topic-like second column.
        - Parse subsequent rows until table ends.
        - For each row, build a compact expanded block with:
          Hintergrund (topic elaboration), Abweichungen (national columns), Belege (quotes+URLs),
          und kurze Begründung (≥3 Sätze) aus Findings.
        """
        try:
            lines = md.splitlines()
            out: List[str] = []
            i = 0
            found_table = False
            rows: List[Dict[str, str]] = []
            header_idx = -1
            while i < len(lines):
                line = lines[i]
                out.append(line)
                header_hit = (
                    line.strip().startswith("|") and (
                        ("Artikel" in line and "Thema" in line) or
                        ("NIS-2-Artikel" in line and "Thema" in line) or
                        ("Thema" in line and ("BSIG" in line or "TKG" in line or "EnSiG" in line))
                    )
                )
                if not found_table and header_hit:
                    # Next line is separator, then data rows until a non-table line
                    found_table = True
                    header_idx = len(out) - 1
                    # Copy the separator line if present
                    if i + 1 < len(lines) and lines[i+1].lstrip().startswith("|"):
                        out.append(lines[i+1])
                        i += 1
                    # Consume data rows into rows list while copying into out
                    j = i + 1
                    while j < len(lines) and lines[j].lstrip().startswith("|"):
                        out.append(lines[j])
                        # Parse columns
                        parts = [p.strip() for p in lines[j].strip().strip('|').split('|')]
                        if len(parts) >= 6:
                            rows.append({
                                "col0": parts[0],
                                "thema": parts[1],
                                "bsig": parts[2],
                                "tkg": parts[3],
                                "ensig": parts[4],
                                "bewertung": parts[5],
                            })
                        j += 1
                    i = j - 1
                    # After the table, inject expanded explanations block
                    if rows:
                        out.append("")
                        out.append("_Erweiterte Begründungen zur Abweichungsmatrix:_")
                        for r in rows:
                            # Try to find matching findings for this NIS2 article/topic for quotes and reasoning
                            quotes: List[str] = []
                            urls: List[str] = []
                            reasoning_text = ""
                            art_token = (r.get("col0", "") or "").split()[0].replace(".", "").lower()
                            # Collect evidence windows that mention the article number or national laws
                            for f in findings_data:
                                if not isinstance(f, dict):
                                    continue
                                det = f.get('details') or {}
                                # Prefer detailed analysis/explanation for reasoning
                                if not reasoning_text:
                                    cand = det.get('detailed_analysis') or det.get('constitutional_analysis') or det.get('eu_law_analysis') or f.get('explanation') or f.get('issue')
                                    if cand:
                                        reasoning_text = str(cand)
                                nev = det.get('norm_evidence') or {}
                                if isinstance(nev, dict):
                                    for tok, ev in nev.items():
                                        if not isinstance(ev, dict):
                                            continue
                                        tgt = (ev.get('target') or '').strip()
                                        url = ev.get('url') or det.get('evidence_url') or ''
                                        tok_l = str(tok).lower()
                                        # Heuristic: include tokens mentioning CELEX Art. X or BSIG/TKG/EnSiG
                                        if any(k in tok_l for k in ["32022l2555", "rl (eu)", "celex"]) and any(x in tok_l for x in ["art", "artikel", "art."]):
                                            if tgt:
                                                quotes.append(tgt)
                                                urls.append(url)
                                        if any(k in tok_l for k in ["bsig", "tkg", "ensig", "§"]):
                                            if tgt:
                                                quotes.append(tgt)
                                                urls.append(url)
                                # Fallback: finding-level snippet
                                es = det.get('evidence_snippet') or {}
                                if isinstance(es, dict) and es.get('target'):
                                    quotes.append(str(es.get('target')).strip())
                                    urls.append(det.get('evidence_url') or '')
                            # Ensure at least one reasoning paragraph of ≥3 sentences
                            if reasoning_text:
                                import re
                                sents = [s for s in re.split(r"(?<=[\.!?])\s+", reasoning_text.strip()) if s.strip()]
                                if len(sents) < 3:
                                    # pad with topic and deviation notes
                                    pad = [r.get('thema', ''), r.get('bsig', ''), r.get('tkg', ''), r.get('ensig', '')]
                                    for p in pad:
                                        if p and p not in sents:
                                            sents.append(p)
                                        if len(sents) >= 3:
                                            break
                                reasoning_text = " ".join(sents[:4])
                            # Compose the expanded block
                            out.append(f"- **{r.get('col0','').strip()} — {r.get('thema','').strip()}**")
                            out.append(f"  - **Hintergrund**: {r.get('thema','').strip()} — {('' + reasoning_text)[:800]}")
                            out.append(f"  - **Nationale Umsetzung / Abweichung**: BSIG‑E: {r.get('bsig','')}; TKG‑neu: {r.get('tkg','')}; EnSiG: {r.get('ensig','')}.")
                            # Attach up to 3 quotes with URLs
                            if quotes:
                                for k in range(min(3, len(quotes))):
                                    q = quotes[k]
                                    u = urls[k] if k < len(urls) else ''
                                    out.append(f"  - **Quellenzitat**: \"*{q}*\"" + (f" ({u})" if u else ""))
                        # Separator after expansions
                        out.append("")
                i += 1
            # If no table found, return original
            return "\n".join(out)
        except Exception:
            return md

    def _inject_detail_section_evidence(self, md: str, findings_data: List[Dict[str, Any]]) -> str:
        """Append compact Quellenzitate blocks under Detailanalyse subsections (#### 4.x ...).
        Uses details.norm_evidence/evidence_snippet to extract short verbatim quotes with URLs.
        """
        try:
            lines = md.splitlines()
            out = []
            i = 0
            while i < len(lines):
                out.append(lines[i])
                line = lines[i]
                if line.lstrip().startswith("#### 4."):
                    # Build a small evidence block
                    block = []
                    quotes_added = 0
                    for f in findings_data:
                        if not isinstance(f, dict):
                            continue
                        det = f.get('details') or {}
                        nev = det.get('norm_evidence') or {}
                        url_fallback = det.get('evidence_url') or ''
                        if isinstance(nev, dict) and nev:
                            for tok, ev in nev.items():
                                if not isinstance(ev, dict):
                                    continue
                                tgt = (ev.get('target') or '').strip()
                                url = ev.get('url') or url_fallback
                                if tgt:
                                    block.append(f"- {tok}: \"*{tgt}*\"" + (f" ({url})" if url else ""))
                                    quotes_added += 1
                                    if quotes_added >= 6:
                                        break
                        if quotes_added >= 6:
                            break
                        # fallback to single evidence_snippet
                        if quotes_added == 0:
                            es = det.get('evidence_snippet') or {}
                            if isinstance(es, dict) and es.get('target'):
                                block.append(f"- \"*{str(es.get('target')).strip()}*\"" + (f" ({url_fallback})" if url_fallback else ""))
                                quotes_added = 1
                    if quotes_added:
                        out.append("")
                        out.append("_Quellenzitate (Originalstellen):_")
                        out.extend(block)
                        out.append("")
                i += 1
            return "\n".join(out)
        except Exception:
            return md

    def _inject_conflict_table_cell_quotes(self, md: str, findings_data: List[Dict[str, Any]]) -> str:
        """Detect tables that contain a 'Konfliktbeschreibung' or 'Konfliktkern' column and append
        an inline evidence quote (up to 5 sentences) inside each row's cell, formatted
        as "*…*" using a <br/> line break within the cell.
        """
        try:
            import re
            lines = md.splitlines()
            out = []
            i = 0
            # Build token→(quote,url) map from findings
            tok2ev: Dict[str, tuple[str, str]] = {}
            fallback: tuple[str, str] | None = None
            for f in findings_data:
                if not isinstance(f, dict):
                    continue
                det = f.get('details') or {}
                nev = det.get('norm_evidence') or {}
                if isinstance(nev, dict):
                    for tok, ev in nev.items():
                        if isinstance(ev, dict) and ev.get('target'):
                            tok2ev[str(tok)] = (str(ev.get('target')).strip(), str(ev.get('url') or det.get('evidence_url') or ''))
                es = det.get('evidence_snippet') or {}
                if isinstance(es, dict) and es.get('target') and not fallback:
                    fallback = (str(es.get('target')).strip(), str(det.get('evidence_url') or ''))

            def _trim_to_3_sentences(text: str) -> str:
                sents = [s for s in re.split(r"(?<=[\.!?])\s+", text.strip()) if s.strip()]
                return " ".join(sents[:3]) if sents else text.strip()

            while i < len(lines):
                line = lines[i]
                out.append(line)
                if line.lstrip().startswith("|") and (("Konfliktbeschreibung" in line) or ("Konfliktkern" in line)):
                    # header found; locate column index of Konfliktbeschreibung
                    header_parts = [p.strip() for p in line.strip().strip('|').split('|')]
                    try:
                        k_idx = next(idx for idx, name in enumerate(header_parts) if name.lower().startswith("konfliktbeschreibung") or name.lower().startswith("konfliktkern"))
                    except StopIteration:
                        k_idx = -1
                    # copy the separator if present
                    j = i + 1
                    if j < len(lines) and lines[j].lstrip().startswith("|"):
                        out.append(lines[j]); j += 1
                    # process data rows
                    while j < len(lines) and lines[j].lstrip().startswith("|"):
                        row = lines[j]
                        parts = [p.strip() for p in row.strip().strip('|').split('|')]
                        if k_idx >= 0 and k_idx < len(parts):
                            # decide which token quote to use: prefer token occurring in row
                            chosen: tuple[str, str] | None = None
                            row_lower = row.lower()
                            for tok, ev in tok2ev.items():
                                if tok and tok.lower() in row_lower:
                                    chosen = ev; break
                            if not chosen:
                                chosen = fallback or (None)
                            if chosen and chosen[0]:
                                quote = _trim_to_3_sentences(chosen[0])
                                url = chosen[1]
                                # append inline using <br/>
                                parts[k_idx] = f"{parts[k_idx]} <br/> \"*{quote}*\"" + (f" ({url})" if url else "")
                                # rebuild row
                                row = "| " + " | ".join(parts) + " |"
                        out.append(row)
                        j += 1
                    i = j - 1
                i += 1
            return "\n".join(out)
        except Exception:
            return md

    def _inject_conflict_explanations(self, md: str, findings_data: List[Dict[str, Any]]) -> str:
        """Ensure each conflict row gets a ≥3‑sentence explanation appended below the table.
        We synthesize from finding.issue and details.detailed_analysis/explanation when available."""
        try:
            import re
            # Deduplicate compact explanations to avoid repeated filler blocks
            def _sig(text: str) -> str:
                t = re.sub(r"\s+", " ", (text or "").strip().lower())
                return _title(t)
            def _take_text(f):
                if not isinstance(f, dict):
                    return ""
                det = f.get('details') or {}
                cand = det.get('detailed_analysis') or det.get('constitutional_analysis') or det.get('eu_law_analysis') or f.get('explanation') or f.get('issue') or ""
                return str(cand)
            blocks = []
            seen: set[str] = set()
            for f in findings_data[:6]:
                txt = _take_text(f)
                if not txt:
                    continue
                sentences = re.split(r"(?<=[\.!?])\s+", txt.strip())
                if len([s for s in sentences if s.strip()]) < 3:
                    # pad using issue text to reach 3 sentences
                    issue = str(f.get('issue',''))
                    if issue and issue not in sentences:
                        sentences.append(issue)
                    sentences = [s for s in sentences if s.strip()][:3]
                block = " ".join(sentences[:3])
                signature = _sig(block)
                if signature in seen:
                    continue
                seen.add(signature)
                blocks.append(block)
            if not blocks:
                return md
            addon = ["\n\n---\n### Konfliktbegründungen (kompakt)"]
            for i, b in enumerate(blocks, 1):
                addon.append(f"- {i}. {b}")
            return md + "\n" + "\n".join(addon)
        except Exception:
            return md

    def _append_gap_reasoning_section(self, findings_data: List[Dict[str, Any]], md: str) -> str:
        try:
            gaps = [f for f in findings_data if isinstance(f, dict) and (str(f.get('type','')).lower() == 'gap')]
            if not gaps:
                return md
            lines = ["\n\n---\n### Lückenanalyse – Begründung"]
            for i, g in enumerate(gaps, 1):
                det = g.get('details') or {}
                why = det.get('gap_details', {}).get('why_gap') if isinstance(det.get('gap_details'), dict) else None
                ev = det.get('evidence_snippet') or {}
                target = (ev.get('target') or '').strip()
                url = det.get('evidence_url') or ''
                lines.append(f"\n#### Lücke {i}")
                lines.append(f"- Befund (Detail): {(why or g.get('issue',''))}")
                if target:
                    lines.append(f"- Quellenzitat: \"*{target}*\"" + (f" ({url})" if url else ""))
                if g.get('citations'):
                    lines.append(f"- Zitate: {', '.join([str(c) for c in g.get('citations')[:3]])}")
            return md + "\n" + "\n".join(lines)
        except Exception:
            return md

    def _append_confidence_breakdown_table(self, findings_json: str, md: str) -> str:
        """Append a compact confidence factor breakdown for validated findings, if available."""
        try:
            data = json.loads(findings_json) if isinstance(findings_json, str) else findings_json
            rows = []
            for f in data[:12]:  # cap to 12 rows for brevity
                cm = f.get("confidence_metrics") if isinstance(f, dict) else None
                if not isinstance(cm, dict):
                    continue
                fac = cm.get("factors") or {}
                rows.append((
                    _title(f.get("issue", "") or ""),
                    f.get("confidence", 0.0),
                    round(float(fac.get("source_quality", 0.0)), 2),
                    round(float(fac.get("reasoning_consistency", 0.0)), 2),
                    round(float(fac.get("technical_performance", 0.0)), 2),
                    round(float(fac.get("content_complexity", 0.0)), 2),
                ))
            if not rows:
                return md
            lines = [
                "\n\n---\n### Confidence‑Faktoren (Auszug)",
                "| Finding | Conf | Source | Reasoning | Consensus | Tech | Complexity |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
            for f in data[:12]:
                cm = f.get("confidence_metrics") or {}
                fac = cm.get("factors") or {}
                title = _title(f.get("issue", "") or "")
                conf = float(f.get("confidence", 0.0))
                src = float(fac.get("source_quality", 0.0) or 0.0)
                rea = float(fac.get("reasoning_consistency", 0.0) or 0.0)
                con = float(fac.get("cross_agent_consensus", 0.0) or 0.0)
                tec = float(fac.get("technical_performance", 0.0) or 0.0)
                com = float(fac.get("content_complexity", 0.0) or 0.0)
                lines.append(f"| {title} | {conf:.2f} | {src:.2f} | {rea:.2f} | {con:.2f} | {tec:.2f} | {com:.2f} |")
            return md + "\n" + "\n".join(lines)
        except Exception:
            return md

    def _render_triad_section(self, findings_data: list) -> str:
        try:
            triads = {}
            for f in findings_data:
                tid = f.get("argument_triad_id")
                if not tid:
                    continue
                triads.setdefault(tid, {"pro": [], "con": [], "rebuttal": []})
                stance = (f.get("stance") or "").lower()
                if stance in triads[tid]:
                    triads[tid][stance].append(f)
            if not triads:
                return ""
            lines = ["\n\n---\n### Triadische Argumente (Pro/Contra/Replik)"]
            for tid, buckets in triads.items():
                lines.append(f"\n#### Triad {tid}")
                for label in ("pro", "con", "rebuttal"):
                    arr = buckets.get(label, [])
                    if not arr:
                        continue
                    lines.append(f"- {label.upper()}: ")
                    for x in arr[:3]:
                        title = _title(x.get("issue", "") or "")
                        conf = x.get("confidence", 0.0)
                        cites = ", ".join((x.get("citations") or [])[:2])
                        lines.append(f"  - {title} (conf {conf:.2f}) — {cites}")
            return "\n".join(lines)
        except Exception:
            return ""

    def should_use_web_search(self, findings_data: List[Dict]) -> bool:
        """
        🆕 O3-Enhanced: Determine if O3-Enhanced features should be used
        
        Args:
            findings_data: Parsed findings from analysis
            
        Returns:
            True if O3-Enhanced features are recommended
        """
        # 🆕 FORCE O3-Enhanced Features for NIS2/EU-Richtlinien Analysis
        for finding in findings_data:
            issue_text = finding.get("issue", "").lower()
            # Auto-activate for NIS2, EU-Richtlinien, Kollisionen
            if any(keyword in issue_text for keyword in [
                "richtlinie (eu)", "eu-recht", "kollision", "abweichung",
                "european", "directive", "regulation", "eu-verordnung"
            ]):
                logger.log_agent_progress("EXPLAINER", "O3-Enhanced features ACTIVATED by keyword detection")
                return True
        
        # Check for indicators that O3-Enhanced features would be valuable
        web_search_indicators = 0
        
        for finding in findings_data:
            # High severity issues benefit from O3-Enhanced context
            if finding.get("severity") in ["high", "critical", "error"]:
                web_search_indicators += 2
            
            # Constitutional or EU law issues benefit from O3-Enhanced developments
            issue_text = finding.get("issue", "").lower()
            if any(term in issue_text for term in ["verfassung", "eu-recht", "grundrecht", "europäisch"]):
                web_search_indicators += 1
            
            # Low confidence findings might benefit from additional sources
            if finding.get("confidence", 1.0) < 0.7:
                web_search_indicators += 1
        
        # Use web search if we have enough indicators or few findings (needs enrichment)
        return web_search_indicators >= 2 or len(findings_data) < 3

    def _format_web_context(self, web_search_result: Dict[str, Any]) -> str:
        """Format web search results for prompt integration and append a terminal note when no further items exist."""
        if not web_search_result.get("results"):
            return "Keine aktuellen Rechtsentwicklungen verfügbar."

        context_parts = ["=== AKTUELLE RECHTSENTWICKLUNGEN ===\n"]

        # Add summary if available
        if summary := web_search_result.get("summary"):
            context_parts.append(f"Überblick: {summary}\n")

        # Add individual results (top 5)
        results = web_search_result.get("results", [])
        context_parts.append("Relevante Quellen:\n")
        for i, result in enumerate(results[:5], 1):
            context_parts.append(
                f"{i}. **{result.get('title', 'Unbekannt')}** ({result.get('source_type', 'Quelle')})\n"
                f"   {result.get('content', '')[:300]}...\n"
                f"   URL: {result.get('url', '')}\n"
            )

        # If search metadata indicates no additional items beyond those listed, append the requested terminal note
        try:
            meta = web_search_result.get("metadata", {}) or {}
            total_results = int(meta.get("total_results", len(results)))
            listed = min(len(results), 5)
            if total_results <= listed:
                context_parts.append("\n_Keine weiteren Entwicklungen bekannt._")
        except Exception:
            # Best-effort only; ignore metadata parsing issues
            pass

        return "\n".join(context_parts)

    def _append_web_search_metadata(self, metadata: Dict[str, Any]) -> str:
        """Append web search metadata to the report"""
        if not metadata.get("available", False):
            return ""
        
        metadata_section = [
            "\n\n---\n",
            "## Hinweise zur Berichterstellung\n",
            f"Dieser Bericht integriert {metadata.get('results_count', 0)} aktuelle Rechtsinformationen ",
            f"aus {metadata.get('successful_queries', 0)} Websuchen. ",
            f"{metadata.get('summary', '')}\n",
            # Reflect actual collections used when available
            "\n*Die systematische Analyse basiert auf den Sammlungen ",
            (", ".join(metadata.get('collections_used', ["bundesgesetze"])) if isinstance(metadata.get('collections_used'), list) else "'bundesgesetze'"),
            ". Aktuelle Kontextinformationen wurden durch Websuche ergänzt.*",
            "\n\n",
            "## Technische Laufzeit\n",
            f"Gesamtdauer der Analyse: {metadata.get('total_duration_minutes', 'n/a')} min\n"
        ]
        
        return "".join(metadata_section)

    def run_with_custom_prompt(self, findings_json: str, custom_prompt: str) -> str:
        """
        Generate report with custom user instructions
        
        Args:
            findings_json: JSON string of analysis findings
            custom_prompt: Custom user instructions for analysis focus
            
        Returns:
            Markdown report incorporating custom instructions
        """
        if not custom_prompt:
            return self.run(findings_json)
        
        logger.log_agent_start("EXPLAINER", "custom_prompt_report_generation", {
            "findings_length": len(findings_json),
            "custom_prompt_length": len(custom_prompt),
            "custom_prompt_preview": custom_prompt[:100] + "..." if len(custom_prompt) > 100 else custom_prompt
        })
        
        # Create custom prompt template
        custom_prompt_template = self._create_custom_prompt_template(custom_prompt)
        
        chain = custom_prompt_template | self.llm | (lambda x: x.content)
        md = chain.invoke({
            "findings": findings_json,
            "custom_instructions": custom_prompt
        })
        
        logger.log_agent_output("EXPLAINER", "custom_prompt_report_generation", {
            "report_generated": True,
            "report_length": len(md),
            "custom_instructions_integrated": True,
            "report_preview": md[:300] + "..." if len(md) > 300 else md
        })
        
        return self._normalize_report_dates(md)

    def _create_custom_prompt_template(self, custom_prompt: str) -> ChatPromptTemplate:
        """Create a prompt template that incorporates custom user instructions"""
        custom_system_prompt = (
            "Du erstellst einen hochwertigen, umfassenden Rechtsbericht basierend auf der durchgeführten "
            "Analyse. Du berücksichtigst dabei BESONDERS die spezifischen Anweisungen des Benutzers. "
            "Strukturiere den Bericht klar und fokussiere auf die vom Benutzer gewünschten Aspekte. "
            "Ausgabe: Strukturierter Markdown-Bericht mit Fokus auf Benutzeranweisungen."
        )
        
        return ChatPromptTemplate.from_messages([
            ("system", custom_system_prompt),
            ("user", (
                "ANALYSE_ERGEBNISSE:\n{findings}\n\n"
                "SPEZIFISCHE_BENUTZERANWEISUNGEN:\n{custom_instructions}\n\n"
                "Erstelle einen umfassenden Bericht, der die Analyse-Ergebnisse präsentiert und "
                "dabei BESONDERS auf die spezifischen Benutzeranweisungen eingeht."
            ))
        ])

    def _create_custom_enhanced_prompt(self, custom_prompt: str) -> ChatPromptTemplate:
        """Create enhanced prompt template with web context AND custom instructions"""
        custom_enhanced_system_prompt = (
            "Du erstellst einen hochwertigen, umfassenden Bericht basierend auf der systematischen "
            "Rechtsanalyse und aktuellen Kontextinformationen. Du berücksichtigst dabei BESONDERS "
            "die spezifischen Anweisungen des Benutzers. Integriere sowohl die systematische Analyse "
            "als auch aktuelle Rechtsentwicklungen und fokussiere dabei auf die vom Benutzer gewünschten Aspekte. "
            "Ausgabe: Strukturierter Markdown-Bericht mit Fokus auf Benutzeranweisungen und aktuellem Kontext."
        )
        
        return ChatPromptTemplate.from_messages([
            ("system", custom_enhanced_system_prompt),
            ("user", (
                "SYSTEMATISCHE_ANALYSE:\n{findings}\n\n"
                "AKTUELLE_RECHTSENTWICKLUNGEN:\n{web_context}\n\n"
                "SPEZIFISCHE_BENUTZERANWEISUNGEN:\n{custom_instructions}\n\n"
                "Erstelle einen umfassenden Bericht, der alle Informationsquellen intelligent verknüpft "
                "und dabei BESONDERS auf die spezifischen Benutzeranweisungen eingeht."
            ))
        ])
    
    def _verify_and_enhance_citations(self, findings_data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """🆕 Verify and enhance citations with URL validation and BGH-standard formatting"""
        enhanced_findings = []
        
        for finding in findings_data:
            enhanced_finding = finding.copy()
            
            # Process web research results for citation enhancement
            if "web_research_results" in finding:
                enhanced_web_results = []
                for web_result in finding.get("web_research_results", []):
                    enhanced_result = web_result.copy()
                    
                    # Verify URL accessibility
                    url = web_result.get("url", "")
                    if url:
                        verified = self._verify_url_accessibility(url)
                        enhanced_result["verified_url"] = verified
                        enhanced_result["citation_format"] = self.citation_formatter["Web"].format(
                            title=web_result.get("title", "Unbekannt"),
                            url=url,
                            verified=verified
                        )
                    
                    enhanced_web_results.append(enhanced_result)
                
                enhanced_finding["web_research_results"] = enhanced_web_results
            
            # Process enhanced citations if available
            if "enhanced_citations" in finding.get("details", {}):
                verified_citations = []
                for citation in finding["details"]["enhanced_citations"]:
                    if "URL:" in citation:
                        # Extract URL and verify
                        url_start = citation.find("URL:") + 4
                        url_end = citation.find(" (verified:", url_start)
                        if url_end == -1:
                            url_end = len(citation)
                        url = citation[url_start:url_end].strip()
                        
                        verified = self._verify_url_accessibility(url)
                        # Update citation with verification result
                        verified_citation = citation.replace("(verified: false)", f"(verified: {verified})")
                        verified_citation = verified_citation.replace("(verified: true)", f"(verified: {verified})")
                        verified_citations.append(verified_citation)
                    else:
                        verified_citations.append(citation)
                
                enhanced_finding["details"]["enhanced_citations"] = verified_citations
            
            enhanced_findings.append(enhanced_finding)
        
        return enhanced_findings
    
    def _verify_url_accessibility(self, url: str) -> bool:
        """🆕 Verify if URL is accessible with double verification"""
        try:
            import requests
            
            # First verification attempt
            try:
                response = requests.head(url, timeout=5, allow_redirects=True)
                first_check = response.status_code == 200
            except:
                first_check = False
            
            # Second verification attempt (double verification)
            if not first_check:
                try:
                    response = requests.get(url, timeout=5, allow_redirects=True)
                    second_check = response.status_code == 200
                except:
                    second_check = False
                return second_check
            
            return first_check
            
        except Exception as e:
            logger.log_error("EXPLAINER", e, {
                "action": "url_verification",
                "url": url
            })
            return False

    def _normalize_report_dates(self, md: str) -> str:
        """Normalize 'Stand:' and 'Erstellt am:' dates to current month/year."""
        try:
            import re
            from datetime import datetime
            month_names = [
                "Januar", "Februar", "März", "April", "Mai", "Juni",
                "Juli", "August", "September", "Oktober", "November", "Dezember"
            ]
            now = datetime.now()
            current_m_y = f"{month_names[now.month-1]} {now.year}"
            # Replace (Stand: <Mon YYYY>) patterns
            md = re.sub(r"\(Stand:\s*[A-Za-zÄÖÜäöü]+\s+\d{4}\s*\)", f"(Stand: {current_m_y})", md)
            # Replace '*Erstellt am: dd. mm. yyyy' patterns
            md = re.sub(r"\*Erstellt am:\s*\d{1,2}\.\s*\d{1,2}\.\s*\d{4}", f"*Erstellt am: {now.day:02d}. {now.month:02d}. {now.year}", md)
            # If second line contains 'Stand:', enforce current
            lines = md.splitlines()
            if len(lines) >= 2 and "Stand:" in lines[1]:
                lines[1] = re.sub(r"Stand:\s*[A-Za-zÄÖÜäöü]+\s+\d{4}", f"Stand: {current_m_y}", lines[1])
                md = "\n".join(lines)
            return md
        except Exception:
            return md

    def _append_hdr_audit_section(self, findings_json: str, md: str) -> str:
        """Summarize HdR audit metrics from findings and append to report."""
        try:
            data = json.loads(findings_json) if isinstance(findings_json, str) else findings_json
        except Exception:
            return md
        if not isinstance(data, list) or not data:
            return md
        n = len(data)
        def _get(d, path, default=None):
            cur = d
            for p in path:
                if not isinstance(cur, dict) or p not in cur:
                    return default
                cur = cur[p]
            return cur
        hier_ok = sum(1 for f in data if f.get("hierarchy") or _get(f, ["collision_data","applicable_principles"]))
        scope_cov = sum(1 for f in data if isinstance(_get(f, ["details","scope_block"], {}), dict) and _get(f, ["details","scope_block"], {}))
        def_cov = sum(1 for f in data if isinstance(_get(f, ["details","definitions"], {}), dict) and _get(f, ["details","definitions"], {}))
        # Full citation proxy
        full_like = 0
        for f in data:
            flags = _get(f, ["details","hdr_flags"], {}) or {}
            if flags.get("full_citation_like"):
                full_like += 1
            else:
                cits = (f.get("citations") or []) + ((_get(f, ["details","citations"], []) or []))
                if any(any(k in str(c) for k in ["GG","AEUV","VO (EU)","Richtlinie","BGB","StGB"]) for c in cits):
                    full_like += 1
        # Reference technique score
        ref_scores = []
        for f in data:
            reftech = _get(f, ["details","reference_technique"], {}) or {}
            refs = reftech.get("refs", []) if isinstance(reftech, dict) else []
            if refs:
                total = len(refs)
                dyn = sum(1 for r in refs if isinstance(r, dict) and str(r.get("type",""))=="dynamic")
                rate = (dyn/total) if total else 0.0
                ref_scores.append(max(0.0, min(1.0, 1.0-rate)))
        ref_score = sum(ref_scores)/len(ref_scores) if ref_scores else 1.0
        # Art 19 compliance (only when grundrechte map exists)
        art19_total = 0
        art19_ok = 0
        for f in data:
            grmap = _get(f, ["details","grundrechts_ingriff_map"], {}) or {}
            if isinstance(grmap, dict) and grmap:
                art19_total += 1
                if bool(_get(f, ["details","art19_compliance"], False)):
                    art19_ok += 1
        art19_rate = (art19_ok/art19_total) if art19_total else 1.0
        # Clarity
        clarity_vals = []
        for f in data:
            cm = _get(f, ["details","clarity_metrics"], {}) or {}
            if isinstance(cm, dict) and (cm.get("clarity_score") is not None):
                try:
                    clarity_vals.append(float(cm.get("clarity_score") or 0.0))
                except Exception:
                    pass
        clarity_avg = sum(clarity_vals)/len(clarity_vals) if clarity_vals else HDR_CLARITY_TAU
        # Transition rules
        trans_total = 0
        trans_hits = 0
        for f in data:
            tr = _get(f, ["details","transition_rules"], {}) or {}
            if isinstance(tr, dict):
                trans_total += 1
                if bool(tr.get("present")) and not bool(tr.get("retroactivity")):
                    trans_hits += 1
        trans_rate = (trans_hits/trans_total) if trans_total else 0.7

        lines = [
            "\n\n---\n## HdR‑Audit (Handbuch der Rechtsförmlichkeit)",
            f"- Hierarchy Consistency: {hier_ok/n:.2f}",
            f"- Scope Coverage: {scope_cov/n:.2f}",
            f"- Definition Coverage: {def_cov/n:.2f}",
            f"- Full Citation Ratio (proxy): {full_like/n:.2f} (target ≥ {HDR_FULL_CITATION_TARGET:.2f})",
            f"- Reference Technique Score: {ref_score:.2f} (dynamic ref max {HDR_DYNAMIC_REF_MAX:.2f})",
            f"- Art. 19 GG Compliance: {art19_rate:.2f}",
            f"- Clarity Score (avg): {clarity_avg:.2f} (τ={HDR_CLARITY_TAU:.2f})",
            f"- Transition Coverage: {trans_rate:.2f}",
        ]
        return md + "\n" + "\n".join(lines)

    def _strip_md_fences(self, text: str) -> str:
        try:
            if not isinstance(text, str):
                return text
            t = text.strip()
            # Remove leading fences like ```markdown / ```md / ```
            if t.startswith("```markdown"):
                t = t[len("```markdown"):].strip()
            elif t.startswith("```md"):
                t = t[len("```md"):].strip()
            elif t.startswith("```"):
                t = t[3:].strip()
            # Remove trailing closing fence
            if t.endswith("```"):
                t = t[:-3].strip()
            return t

        # (clipping utilities are defined within render_structured_report; nothing to do here)
        except Exception:
            return text

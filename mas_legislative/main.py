import argparse, os, sys
import json
from dotenv import load_dotenv

# Ensure environment variables (including LangSmith tracing) are loaded before any other imports
load_dotenv(os.getenv("ENV_FILE", ".env"))

# macOS OpenMP duplicate runtime mitigation (OMP Error #15)
# Ensure this is set before importing any libraries that may load libomp
if sys.platform == "darwin":
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    os.environ.setdefault("OMP_NUM_THREADS", os.getenv("OMP_NUM_THREADS", "1"))

# Proactively disable LangSmith tracing if endpoint is unreachable to avoid noisy multipart errors
def _maybe_disable_langsmith_tracing():
    try:
        tracing = str(os.getenv("LANGCHAIN_TRACING_V2", "")).lower() == "true"
        if not tracing:
            return
        endpoint = os.getenv("LANGCHAIN_ENDPOINT", "https://api.smith.langchain.com").rstrip("/")
        api_key = os.getenv("LANGCHAIN_API_KEY", "")
        # Lightweight HTTP check with a very small timeout; avoids blocking runs when LangSmith is unreachable
        try:
            import requests  # requests is part of requirements
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
            # Use a harmless endpoint; any HTTP response (even 401) means host is reachable
            requests.get(f"{endpoint}/api/sessions", headers=headers, timeout=2)
        except Exception as http_err:
            os.environ["LANGCHAIN_TRACING_V2"] = "false"
            print(f"[LangSmith] Tracing disabled (offline): {http_err}")
    except Exception as err:
        # Fail-safe: never block startup due to observability
        try:
            os.environ["LANGCHAIN_TRACING_V2"] = "false"
        except Exception:
            pass
        print(f"[LangSmith] Tracing disabled due to initialization error: {err}")

_maybe_disable_langsmith_tracing()

# Remove problematic paths and add current directory to Python path
sys.path = [p for p in sys.path if 'deer-flow' not in p]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from graph.mas_graph_faiss import build_faiss_graph
from graph.mas_graph_faiss import build_minimal_graph
from graph.mas_graph_faiss import CANONICAL_AGENT_KEYS
from config import OUTPUT_REPORT, OUTPUT_DIR
from utils.logger import logger
from mas_legislative.utils.audit import LangChainAuditCallbackHandler, AuditManager
from mas_legislative.tools import md_to_pdf as mdpdf
from datetime import datetime
from langgraph.errors import GraphRecursionError
from mas_legislative.agents.explainer import ExplainerAgent

def main():
    parser = argparse.ArgumentParser(description="Run Legislative MAS (PDF or prompt-only)")
    parser.add_argument("pdf_path", nargs="?", default=None, help="Path to draft bill PDF (optional if --prompt is provided)")
    parser.add_argument("-o", "--output", default=OUTPUT_REPORT, help="Output Markdown file (default: reports/report.md)")
    parser.add_argument("--prompt", type=str, default="", help="Custom analysis instructions for the AI system")
    parser.add_argument("--pdf", action="store_true", help="Also export a nicely formatted PDF next to the Markdown report")
    parser.add_argument("--audit", choices=["none", "light", "full"], default=os.getenv("MAS_AUDIT_LOG_LEVEL", "light"), help="Audit log level for JSONL run logs (overrides MAS_AUDIT_LOG_LEVEL)")
    parser.add_argument("--mode", choices=["standard", "detailed", "intelligent"], default=os.getenv("MAS_RETRIEVAL_MODE", "intelligent"), help="Retrieval/Research mode: standard (faster), detailed (max quality), intelligent (judge-driven micro-loops)")
    parser.add_argument("--agents", choices=["auto", "all"], default=os.getenv("MAS_AGENTS", "auto"), help="Agent scheduling: auto (planner decides) or all (force full sequence)")
    parser.add_argument("--agent-list", type=str, default="", help="Comma-separated list of analysis agents to run (e.g., AdvancedCollisionDetector,ConstitutionEUVerifier)")
    # Evaluation flags
    parser.add_argument("--eval", action="store_true", help="Run evaluation after analysis (RAGAS by default; LCGS if RAGAS=0)")

    parser.add_argument("--eval-pdf", type=str, default="", help="Path to a reference PDF to evaluate against (runs a second analysis and compares findings)")
    parser.add_argument("--eval-csv", type=str, default="/Users/karsten/MAT/reports/eval_results.csv", help="CSV path to append LCGS results")
    args = parser.parse_args()

    # Normalize optional user-provided agent list
    selected_agents: list[str] = []
    if args.agent_list:
        raw_agents = [item.strip() for item in args.agent_list.split(",") if item.strip()]
        if raw_agents:
            # Map frontend/CLI IDs to backend canonical agent names
            frontend_to_backend = {
                "harmonization-agent": "AdvancedHarmonizationAgent",
                "collision-detector": "AdvancedCollisionDetector",
                "constitution-eu-verifier": "ConstitutionEUVerifier",
                "fundamental-rights-agent": "FundamentalRightsAgent",
                "competence-agent": "CompetenceAgent",
                "delegation-checker": "AdvancedDelegationChecker",
                "temporal-logic-agent": "AdvancedTemporalLogicAgent",
                "structure-agent": "AdvancedStructureAgent",
                "language-reviewer": "AdvancedLanguageReviewer",
            }
            # Also support direct canonical names (case-insensitive)
            canonical_lookup = {agent.lower(): agent for agent in CANONICAL_AGENT_KEYS}
            
            seen: set[str] = set()
            for agent in raw_agents:
                agent_lower = agent.lower()
                # Try frontend ID first, then canonical name
                canonical = frontend_to_backend.get(agent_lower) or canonical_lookup.get(agent_lower)
                if canonical and canonical not in seen:
                    selected_agents.append(canonical)
                    seen.add(canonical)

    # Initialize workflow logging
    logger.log_workflow_start(args.pdf_path or "(prompt-only)", args.output)

    # Require at least a PDF or a prompt
    if not args.pdf_path and not args.prompt:
        logger.log_error("SYSTEM", ValueError("Either a PDF path or --prompt must be provided"), {
            "working_directory": os.getcwd()
        })
        print("Usage error: provide a PDF path or --prompt for prompt-only analysis")
        sys.exit(2)

    if args.pdf_path and not os.path.exists(args.pdf_path):
        logger.log_error("SYSTEM", FileNotFoundError(f"PDF not found: {args.pdf_path}"), {
            "pdf_path": args.pdf_path,
            "working_directory": os.getcwd()
        })
        print("PDF not found:", args.pdf_path)
        sys.exit(1)

    try:
        # Build workflow
        logger.log_agent_start("SYSTEM", "workflow_build", {
            "graph_type": "Enhanced FAISS-based LangGraph StateGraph",
            "agents_available": "All specialized legislative agents",
            "architecture": "FAISS vector store (eliminates chunk recursion)"
        })
        
        # Expose audit level as env for graph-level logging
        if args.audit:
            os.environ["MAS_AUDIT_LOG_LEVEL"] = args.audit
        # Expose retrieval mode centrally for all components
        if args.mode:
            os.environ["MAS_RETRIEVAL_MODE"] = args.mode
        # Expose agent scheduling mode for graph
        if args.agents:
            os.environ["MAS_AGENTS"] = args.agents
        # RFI-max defaults (mode-agnostic where requested)
        # Default to intelligent if not explicitly set via CLI/env
        os.environ.setdefault("MAS_RETRIEVAL_MODE", "intelligent")
        # Persist effective runtime mode for reporter (not overridden by later internal switches)
        try:
            os.environ["RUNTIME_RETRIEVAL_MODE"] = os.environ.get("MAS_RETRIEVAL_MODE", "standard").strip().lower()
        except Exception:
            pass
        os.environ.setdefault("ENABLE_RERANKER", "1")
        os.environ.setdefault("ENABLE_HYDE", "1")
        os.environ.setdefault("HYDE_TRIGGER_BARE_ANCHOR_ONLY", "0")
        # Mode-sensitive HyDE defaults: in intelligent mode, avoid global forcing for micro-loops
        if str(os.getenv("MAS_RETRIEVAL_MODE", "")).lower() == "intelligent":
            os.environ.setdefault("HYDE_FORCE", "0")
        else:
            os.environ.setdefault("HYDE_FORCE", "1")
        os.environ.setdefault("ENABLE_REFERENCE_EXPANSION", "1")
        os.environ.setdefault("EVAL_STRICT", "0")
        os.environ.setdefault("REQUIRE_CANONICAL", "1")
        # Enforce strict dual-evidence by default to avoid low-substance reports
        os.environ.setdefault("STRICT_DUAL_EVIDENCE", "1")
        # User-requested performance/quality defaults
        os.environ.setdefault("MAS_AGENTS", "auto")
        os.environ.setdefault("INTENT_REFORMULATION_MAX", "1")
        os.environ.setdefault("COV_MAX_RETRIES", "1")
        os.environ.setdefault("RERANKER_TOPN", "20")
        os.environ.setdefault("PDF_MIN_NORM_SCORE", "0.35")
        os.environ.setdefault("MAX_CONTEXT_CHUNKS", "4")
        os.environ.setdefault("HYDE_BLEND_ALPHA", "0.6")
        # Ensure HyDE uses a valid compact model by default
        os.environ.setdefault("HYDE_MODEL", "gpt-5")
        # Ensure strict evidence gate is active before workflow when running evaluation
        if args.eval:
            os.environ["EVAL_STRICT"] = "1"
        # Initialize audit callbacks and manager
        callback_handler = LangChainAuditCallbackHandler()
        audit_manager = AuditManager(OUTPUT_DIR)

        workflow = build_faiss_graph()
        # Sanity: ensure workflow is a compiled graph with invoke
        if not hasattr(workflow, "invoke"):
            logger.log_error("SYSTEM", Exception("Workflow builder returned non-invokable object"), {
                "details": str(type(workflow)),
                "remediation": "Check graph compilation errors in build_faiss_graph()."
            })
            print("❌ Analysis failed: Graph build returned non-invokable object.")
            sys.exit(1)
        
        logger.log_agent_output("SYSTEM", "workflow_build", {
            "workflow_built": True,
            "graph_compiled": True
        })
        
        # Run analysis
        logger.log_agent_start("WORKFLOW", "full_analysis", {
            "input_pdf": args.pdf_path,
            "output_target": args.output,
            "analysis_type": "Multi-agent legislative analysis with custom instructions" if args.prompt else "Multi-agent legislative analysis",
            "custom_prompt_provided": bool(args.prompt),
            "custom_prompt_preview": args.prompt[:100] + "..." if len(args.prompt) > 100 else args.prompt
        })
        
        # Prepare initial state supporting prompt-only
        initial_state: dict = {}
        if args.pdf_path:
            initial_state["pdf_path"] = args.pdf_path
            # Expose CURRENT_PDF_PATH for downstream components (e.g., Tavily law hinting)
            try:
                os.environ["CURRENT_PDF_PATH"] = args.pdf_path
            except Exception:
                pass
        # Only apply a prompt if user provided one; system-level defaults live in agent system prompts
        if args.prompt:
            initial_state["custom_prompt"] = args.prompt
            logger.log_agent_progress(
                "SYSTEM",
                "Custom prompt integration",
                f"User instructions: {args.prompt[:150]}{'...' if len(args.prompt) > 150 else ''}"
            )

        if selected_agents:
            initial_state["user_selected_agents"] = selected_agents
            logger.log_agent_progress(
                "SYSTEM",
                "User-selected agent subset",
                {
                    "requested_agents": selected_agents,
                    "count": len(selected_agents),
                    "enforcement": "STRICT - Only these agents will run"
                }
            )
            # CRITICAL LOG: User selection applied
            print(f"\n{'='*80}")
            print(f"🎯 USER AGENT SELECTION APPLIED")
            print(f"   Selected: {selected_agents}")
            print(f"   Count: {len(selected_agents)}")
            print(f"   Mode: STRICT ENFORCEMENT")
            print(f"{'='*80}\n")

        # Normal graph execution
        # Pass callback handler to LangChain runtime if supported by the compiled graph
        # Many LangGraph executors forward callbacks through LCEL runnables.
        # Robust execution with partial-state streaming and graceful fallback on recursion
        latest_state: dict = {}
        try:
            # Prefer streaming to capture partial progress for fallback reporting
            try:
                for update in workflow.stream(initial_state, config={"recursion_limit": 35, "callbacks": [callback_handler]}):  # type: ignore[attr-defined]
                    if isinstance(update, dict):
                        # Merge partial diffs into latest_state
                        for _node, diff in update.items():
                            if isinstance(diff, dict):
                                latest_state.update(diff)
            except TypeError:
                # If callbacks not supported in this build
                for update in workflow.stream(initial_state, config={"recursion_limit": 35}):  # type: ignore[attr-defined]
                    if isinstance(update, dict):
                        for _node, diff in update.items():
                            if isinstance(diff, dict):
                                latest_state.update(diff)
            # After successful stream, treat the accumulated state as final
            final_state = latest_state
        except GraphRecursionError as gre:
            # Graceful degradation: synthesize a report from whatever we have
            logger.log_error("SYSTEM", gre, {"action": "graph_recursion_limit", "note": "Graceful fallback to best-effort report"})
            # Try to build a best-effort report from validated findings or findings
            findings = []
            try:
                findings = latest_state.get("validated_findings") or latest_state.get("findings") or []
            except Exception:
                findings = []

            report_md = ""
            if findings:
                try:
                    # Sanitize complex objects (pydantic, datetime) to JSON-serializable dicts
                    import datetime as _dt
                    def _sanitize(obj):
                        if isinstance(obj, dict):
                            return {k: _sanitize(v) for k, v in obj.items()}
                        if hasattr(obj, "dict"):
                            try:
                                return _sanitize(obj.dict())  # type: ignore[attr-defined]
                            except Exception:
                                pass
                        if isinstance(obj, (list, tuple)):
                            return [_sanitize(x) for x in obj]
                        if isinstance(obj, (_dt.datetime, _dt.date)):
                            return obj.isoformat()
                        return obj
                    clean = [_sanitize(f if isinstance(f, dict) else (f.dict() if hasattr(f, "dict") else {})) for f in findings]
                    payload = json.dumps(clean, ensure_ascii=False)
                    explainer = ExplainerAgent()
                    # Prefer deterministic structured renderer
                    try:
                        report_md = explainer.render_structured_report(payload)
                    except Exception:
                        report_md = explainer.run(payload, custom_prompt=latest_state.get("custom_prompt", ""))
                except Exception as ex:
                    logger.log_error("EXPLAINER", ex, {"action": "fallback_render"})
                    report_md = "# Bericht (Fallback)\n\nEin Fehler trat während der Analyse auf (Recursion Limit). Ein vollständiger Bericht konnte nicht generiert werden."
            else:
                # No findings captured → minimal graph fallback to ensure some output
                try:
                    mg = build_minimal_graph()
                    try:
                        fallback_state = mg.invoke({k: v for k, v in initial_state.items() if k in ("pdf_path", "custom_prompt")})  # type: ignore[attr-defined]
                    except TypeError:
                        # Older builds may not support invoke(); try stream once
                        fallback_state = {}
                        for upd in mg.stream({k: v for k, v in initial_state.items() if k in ("pdf_path", "custom_prompt")}):  # type: ignore[attr-defined]
                            if isinstance(upd, dict):
                                for _n, d in upd.items():
                                    if isinstance(d, dict):
                                        fallback_state.update(d)
                    report_md = fallback_state.get("report_md", "# Bericht (Fallback)\n\nKeine Inhalte verfügbar.")
                except Exception as ex:
                    logger.log_error("SYSTEM", ex, {"action": "minimal_graph_fallback"})
                    report_md = "# Bericht (Fallback)\n\nEin Fehler trat während der Analyse auf (Recursion Limit)."

            final_state = {**latest_state, "report_md": report_md}

        # Ensure output directory exists
        out_dir = os.path.dirname(args.output) or OUTPUT_DIR
        if not os.path.isabs(args.output):
            # Place relative outputs into reports dir by default
            args.output = os.path.join(OUTPUT_DIR, args.output)
            out_dir = OUTPUT_DIR
        os.makedirs(out_dir, exist_ok=True)

        # Save report
        report_md = final_state.get("report_md", "# Kein Bericht erzeugt")
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(report_md)
        
        # Optionally export PDF
        if args.pdf:
            try:
                pdf_path = mdpdf.md_to_pdf(args.output)
                logger.log_agent_progress("SYSTEM", "PDF export", f"Generated: {pdf_path}")
            except Exception as pdf_err:
                logger.log_error("SYSTEM", pdf_err, {"action": "md_to_pdf"})

        # Cross-Agent Learning: analyze and log system patterns (Phase 3)
        try:
            from mas_legislative.agents.cross_agent_learner import CrossAgentLearner
            cal = CrossAgentLearner()
            agent_findings = {}
            try:
                agent_findings = final_state.get("agent_findings", {}) or {}
            except Exception:
                agent_findings = {}
            validated = final_state.get("validated_findings") or []
            if not validated:
                validated = final_state.get("findings", []) or []
            # Guard: require both validated findings and at least one authoritative web hit before CAL
            web_hits = 0
            try:
                for f in (validated or []):
                    if isinstance(f, dict):
                        det = f.get("details") or {}
                        if isinstance(det, dict):
                            web_hits += int(det.get("web_official_hits", 0) or 0)
            except Exception:
                web_hits = 0
            if (not validated) or (web_hits <= 0):
                # Non-fatal: log and skip CAL rather than raising
                logger.log_agent_output("CROSS_AGENT_LEARNER", "skip", {
                    "reason": "insufficient_evidence_for_CAL",
                    "validated": len(validated),
                    "web_official_hits": int(web_hits)
                })
                raise SystemExit  # gentle exit from CAL block
            if not agent_findings:
                agent_findings = {"ALL_AGENTS": validated}

            synthesis = cal.synthesize_knowledge(agent_findings, {
                "query": os.path.basename(args.pdf_path) if args.pdf_path else (args.prompt[:80] if args.prompt else ""),
                "collections": ["bundesgesetze", "eu_law"],
                "retrieval_strategy": os.getenv("MAS_RETRIEVAL_MODE", "standard")
            })
            patterns = cal.detect_system_patterns()

            logger.log_agent_output("CROSS_AGENT_LEARNER", "synthesis", synthesis)
            logger.log_agent_output("CROSS_AGENT_LEARNER", "patterns", patterns)
        except SystemExit:
            pass
        except Exception as cal_err:
            logger.log_error("CROSS_AGENT_LEARNER", cal_err, {"action": "post_workflow_learning"})

        # Generate compliance report artifact
        try:
            validated = final_state.get("validated_findings") or final_state.get("findings", []) or []
            # Normalize to dicts for the AuditManager
            norm_findings = []
            for f in validated:
                if isinstance(f, dict):
                    norm_findings.append(f)
                else:
                    try:
                        norm_findings.append(f.dict())  # type: ignore[attr-defined]
                    except Exception:
                        pass
            comp_path = audit_manager.generate_compliance_report(norm_findings)
            logger.log_agent_progress("SYSTEM", "compliance_report", f"Generated: {comp_path}")
        except Exception as comp_err:
            logger.log_error("SYSTEM", comp_err, {"action": "generate_compliance_report"})

        # Log successful completion (includes LLM token totals in CLI)
        total_findings = len(final_state.get("findings", []))
        logger.log_workflow_complete(total_findings, args.output)

        # Propagate total duration into report metadata for rendering
        try:
            from mas_legislative.utils.logger import logger as _lg
            import time as _t
            duration_sec = _t.time() - _lg.start_time
            duration_min = duration_sec / 60.0
            # Update the final report with a runtime footer via Explainer metadata hook (if used)
            # Here we append a simple line if not already present
            if args.output and os.path.exists(args.output):
                try:
                    with open(args.output, "a", encoding="utf-8") as f:
                        f.write("\n\n---\n## Technische Laufzeit\n")
                        f.write(f"Gesamtdauer der Analyse: {duration_min:.2f} min\n")
                        try:
                            from mas_legislative.utils.audit import get_llm_token_totals
                            tkn = get_llm_token_totals()
                            f.write(f"LLM input: {int(tkn.get('input_tokens',0))}\n")
                            f.write(f"LLM output: {int(tkn.get('output_tokens',0))}\n")
                        except Exception:
                            pass
                except Exception:
                    pass
        except Exception:
            pass

        # ENHANCED RFI: Retrieval Fitness Index with optimization validation
        try:
            from mas_legislative.tools.rfi_metrics import compute_rfi_from_state, append_rfi_csv
            from mas_legislative.tools.rfi_optimizer import rfi_optimizer
            
            # Compute final RFI metrics
            metrics = compute_rfi_from_state(final_state)
            
            # RFI Quality Assessment
            rfi_score = metrics.get('RFI', 0.0)
            rfi_status = "EXCELLENT" if rfi_score >= 0.95 else "GOOD" if rfi_score >= 0.8 else "NEEDS_IMPROVEMENT" if rfi_score >= 0.5 else "CRITICAL"
            
            # Detailed component analysis
            component_analysis = rfi_optimizer.analyze_rfi_gaps(final_state)
            
            rfi_csv = "/Users/karsten/MAT/reports/eval_results_RFI.csv"
            # Derive runtime minutes for CSV
            try:
                from mas_legislative.utils.logger import logger as _lg
                import time as _t
                runtime_min = (_t.time() - _lg.start_time) / 60.0
            except Exception:
                runtime_min = 0.0

            meta = {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "pdf_path": args.pdf_path or "",
                "report_path": args.output,
                "rfi_status": rfi_status,
                "optimization_applied": True,
                # propagate memory/efficiency telemetry if available
                "memory_metrics": final_state.get("memory_metrics", {}),
                "runtime_min": runtime_min,
            }
            append_rfi_csv(rfi_csv, meta, metrics)
            
            # ENHANCED CLI output with status and recommendations
            print(f"\n🎯 RFI ASSESSMENT: {rfi_status}")
            print(f"RFI: {metrics.get('RFI', 0.0):.3f}/1.000 | PAC {metrics.get('PAC',0.0):.2f} HMQ {metrics.get('HMQ',0.0):.2f} LMR {metrics.get('LMR',0.0):.2f} CRR {metrics.get('CRR',0.0):.2f} DEA {metrics.get('DEA',0.0):.2f} TAS {metrics.get('TAS',0.0):.2f} HY {metrics.get('HY',0.0):.2f}")
            
            # Show critical gaps if any
            if component_analysis.get("recommendations"):
                print("\n📋 RFI OPTIMIZATION RECOMMENDATIONS:")
                for rec in component_analysis["recommendations"][:3]:
                    print(f"   • {rec}")
            
            # Enhanced report footer with detailed RFI analysis
            try:
                with open(args.output, "a", encoding="utf-8") as f:
                    f.write(f"\n### Retrieval Fitness Index (RFI) - {rfi_status}\n")
                    f.write(f"**Gesamt-RFI: {metrics.get('RFI', 0.0):.3f}/1.000** ({rfi_status})\n\n")
                    f.write("#### Komponenten-Breakdown:\n")
                    f.write(f"- **PAC** (PDF Anchor Coverage): {metrics.get('PAC', 0.0):.3f} (Gewichtung: 25%)\n")
                    f.write(f"- **HMQ** (Hybrid Match Quality): {metrics.get('HMQ', 0.0):.3f} (Gewichtung: 20%)\n")
                    f.write(f"- **LMR** (Law‑Hint/ECLI/CELEX Rate): {metrics.get('LMR', 0.0):.3f} (Gewichtung: 15%)\n")
                    f.write(f"- **CRR** (Canonical Resolution Rate): {metrics.get('CRR', 0.0):.3f} (Gewichtung: 10%)\n")
                    f.write(f"- **DEA** (Dual‑Evidence Availability): {metrics.get('DEA', 0.0):.3f} (Gewichtung: 10%)\n")
                    f.write(f"- **TAS** (Tavily Authority Score): {metrics.get('TAS', 0.0):.3f} (Gewichtung: 10%)\n")
                    f.write(f"- **HY** (HyDE Yield): {metrics.get('HY', 0.0):.3f} (Gewichtung: 10%)\n")
                    
                    if component_analysis.get("recommendations"):
                        f.write("\n#### Optimierungsempfehlungen:\n")
                        for rec in component_analysis["recommendations"]:
                            f.write(f"- {rec}\n")
            except Exception:
                pass
        except Exception as rfi_err:
            logger.log_error("EVAL", rfi_err, {"action": "enhanced_rfi_metrics"})

        # Optional evaluation: RAGAS (default) or LCGS when RAGAS=0
        if args.eval:
            try:
                if not args.eval_pdf:
                    raise ValueError("--eval requires --eval-pdf")
                from config import RAGAS_MODE
                if int(RAGAS_MODE) == 1:
                    logger.log_agent_start("EVAL", "ragas", {"reference_pdf": args.eval_pdf})
                    from mas_legislative.tools.eval_ragas import run_ragas_evaluation
                    scores = run_ragas_evaluation(
                        pdf_path=args.pdf_path or "",
                        report_path=args.output,
                        gold_pdf_path=args.eval_pdf,
                        csv_path=args.eval_csv,
                    )
                    logger.log_agent_output("EVAL", "ragas", scores)
                else:
                    from agents.eval_agent import EvalAgent
                    eval_agent = EvalAgent()
                    logger.log_agent_start("EVAL", "lcgs", {"reference_pdf": args.eval_pdf})

                    def _not_error(f):
                        if hasattr(f, 'severity'):
                            return f.severity != 'error'
                        if isinstance(f, dict):
                            return f.get('severity') != 'error'
                        return True

                    preds_findings = final_state.get("validated_findings") or final_state.get("findings", [])
                    preds_findings = [f for f in preds_findings if _not_error(f)]

                    os.environ["EVAL_GOLD_PDF_PATH"] = args.eval_pdf
                    os.environ.setdefault("EVAL_STRICT", "1")

                    lcgs_result = eval_agent.run_content_only(
                        preds_findings=preds_findings,
                        csv_path=args.eval_csv,
                        pdf_path=args.pdf_path or "",
                        report_path=args.output,
                        gold_pdf_path=args.eval_pdf,
                    )

                    def _fmt_scales(val):
                        try:
                            v = float(val or 0)
                        except Exception:
                            v = 0.0
                        if v > 1.0:
                            return f"{v:.2f}% ({v/100:.4f})"
                        return f"{v*100:.2f}% ({v:.4f})"

                    l = lcgs_result.get("LCGS")
                    lr = lcgs_result.get("LCGS_raw")
                    logger.log_agent_output(
                        "EVAL",
                        "lcgs",
                        {
                            "LCGS_percent": (float(l) if isinstance(l, (int, float)) and float(l) > 1 else float(l or 0) * 100),
                            "LCGS_0_1": (float(l)/100 if isinstance(l, (int, float)) and float(l) > 1 else float(l or 0)),
                            "LCGS_raw_percent": (float(lr) if isinstance(lr, (int, float)) and float(lr) > 1 else float(lr or 0) * 100),
                            "LCGS_raw_0_1": (float(lr)/100 if isinstance(lr, (int, float)) and float(lr) > 1 else float(lr or 0)),
                        },
                    )
                    print(f"LCGS: {_fmt_scales(l)} (raw: {_fmt_scales(lr)})")
            except Exception as eval_err:
                logger.log_error("EVAL", eval_err, {
                    "action": "evaluation",
                    "eval_pdf": args.eval_pdf,
                    "csv_path": args.eval_csv
                })
        
    except Exception as e:
        logger.log_error("SYSTEM", e, {
            "pdf_path": args.pdf_path,
            "output_path": args.output,
            "error_location": "main_workflow"
        })
        print(f"❌ Analysis failed: {str(e)}")
        raise

if __name__ == "__main__":
    main()

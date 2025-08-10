"""
Enhanced MAS Graph with FAISS Architecture
Eliminates chunk iteration recursion and enables direct PDF-to-Qdrant comparison
"""

from langgraph.graph import StateGraph, END
from typing import Dict, List, Any, Optional, Tuple, TypedDict
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import retrieval as retr
from tools.retrieval import validate_collection_access, get_available_collections
from tools.pdf_loader import load_pdf
from tools.faiss_pdf_store import load_pdf_to_faiss, search_pdf_faiss, compare_pdf_with_laws, is_faiss_loaded, get_faiss_status
from agents.planner_agent import AdvancedPlannerAgent
from agents.base import Finding, ConfidenceMetrics, AgentScratchpad
from config import TOP_K
from agents.constitution_eu_verifier import ConstitutionEUVerifier
from agents.collision_detector import AdvancedCollisionDetector
from agents.delegation_checker import AdvancedDelegationChecker
from agents.temporal_agent import AdvancedTemporalLogicAgent
from agents.structure_agent import AdvancedStructureAgent
from agents.language_reviewer import AdvancedLanguageReviewer
from agents.explainer import ExplainerAgent
from utils.logger import logger
import json
from tools.quality_gates import validate_phase1_gates

# Enhanced Agent Map with new collision-aware agents
AGENT_MAP = {
    "ConstitutionEUVerifier": ConstitutionEUVerifier(),
    "AdvancedCollisionDetector": AdvancedCollisionDetector(),
    "AdvancedDelegationChecker": AdvancedDelegationChecker(),
    "AdvancedTemporalLogicAgent": AdvancedTemporalLogicAgent(),
    "AdvancedStructureAgent": AdvancedStructureAgent(),
    "AdvancedLanguageReviewer": AdvancedLanguageReviewer(),
    # Legacy compatibility
    "constitution_eu_verifier": ConstitutionEUVerifier(),
    "collision_detector": AdvancedCollisionDetector(),
    "delegation_checker": AdvancedDelegationChecker(),
    "temporal_agent": AdvancedTemporalLogicAgent(),
    "structure_agent": AdvancedStructureAgent(),
    "language_reviewer": AdvancedLanguageReviewer(),
}

def build_faiss_graph():
    """Build enhanced workflow graph with FAISS architecture"""
    g = StateGraph(dict)

    planner = AdvancedPlannerAgent()
    explainer = ExplainerAgent()

    def preprocess_and_load_faiss(state):
        logger.log_step_progress(1, 4, "Enhanced document preprocessing - PDF to FAISS vector store or prompt-only init")

        pdf_path = state.get("pdf_path")

        if pdf_path and not state.get("ablation_disable_faiss", False):
            logger.log_agent_start("SYSTEM", "faiss_preprocessing", {
                "pdf_path": pdf_path,
                "task": "Load PDF into FAISS vector store for direct semantic search",
                "architecture": "FAISS-based (eliminates chunk iteration)"
            })

            # Load PDF content
            logger.log_agent_progress("SYSTEM", "Loading PDF document")
            text = load_pdf(pdf_path)

            # Load PDF into FAISS vector store with persistence
            logger.log_agent_progress("SYSTEM", "Creating persistent FAISS vector store for semantic search")
            faiss_success = load_pdf_to_faiss(text, pdf_path)
        else:
            # Prompt-only mode: no PDF, no FAISS loading
            logger.log_agent_start("SYSTEM", "prompt_only_init", {
                "task": "Initialize prompt-only analysis without PDF",
                "architecture": "Qdrant retrieval + agents + dashboard"
            })
            text = ""  # no PDF text
            faiss_success = False
        
        # Verify FAISS is actually loaded and persistent
        if faiss_success:
            faiss_status = get_faiss_status()
            logger.log_agent_progress("SYSTEM", "FAISS persistency verification", 
                                    f"Loaded: {faiss_status['is_loaded']}, Documents: {faiss_status['documents_count']}")
            
            # Double-check with is_faiss_loaded for reliability
            faiss_success = is_faiss_loaded()
        
        if pdf_path and not faiss_success and not state.get("ablation_disable_faiss", False):
            faiss_status = get_faiss_status()
            logger.log_error("SYSTEM", Exception("FAISS loading failed"), {
                "fallback": "proceeding_without_faiss",
                "pdf_path": pdf_path,
                "faiss_status": faiss_status
            })
        
        state["pdf_text"] = text
        state["faiss_available"] = faiss_success
        state["faiss_status"] = get_faiss_status()  # Store detailed status
        
        # Enhanced planning with document preview and custom prompt
        custom_prompt = state.get("custom_prompt", "")
        base_task = "Analyse Gesetzesentwurf auf Verfassungs- und EU-Rechtskonformität"
        if pdf_path:
            base_task += " mit direkter PDF-Suche"
        
        if custom_prompt:
            enhanced_task = f"{base_task}\n\nSpezifische Benutzeranweisungen: {custom_prompt}"
            logger.log_agent_progress("PLANNER", "Custom instructions integration", 
                                    f"Planning with user focus: {custom_prompt[:100]}{'...' if len(custom_prompt) > 100 else ''}")
        else:
            enhanced_task = base_task
        
        logger.log_agent_progress("PLANNER", "Enhanced planning with FAISS architecture")
        # Use enhanced planner with scratchpad
        try:
            planning_result, scratchpad = planner.plan_comprehensive_with_scratchpad(
                task=enhanced_task,
                document_preview=text[:3000] if text else None,
                custom_prompt=custom_prompt
            )
        except Exception as e:
            # Fallback to legacy planner
            logger.log_error("PLANNER", e, {"action": "enhanced_planning_fallback"})
            planning_result = planner.plan_comprehensive(
                task=enhanced_task,
                document_preview=text[:3000] if text else None,
                custom_prompt=custom_prompt
            )
            scratchpad = None
        
        # Store planning results and scratchpad
        state["sequence"] = planning_result["agent_sequence"]
        state["collections"] = planning_result["collections"]
        state["collection_weights"] = planning_result.get("collection_weights", {})
        state["planning_reasoning"] = planning_result.get("reasoning", "")
        state["planning_result"] = planning_result
        state["scratchpad"] = scratchpad
        state["findings"] = []
        
        # Log custom prompt integration if available
        if custom_prompt:
            logger.log_agent_progress("PLANNER", "Custom user instructions detected", 
                                    f"Will integrate custom prompt into all agent analyses: {custom_prompt[:100]}{'...' if len(custom_prompt) > 100 else ''}")
        
        logger.log_agent_output("SYSTEM", "faiss_preprocessing", {
            "pdf_text_length": len(text),
            "faiss_loaded": faiss_success,
            "planned_sequence": planning_result["agent_sequence"],
            "selected_collections": planning_result["collections"],
            "collection_weights": planning_result["collection_weights"],
            "architecture": "FAISS-based semantic search ready"
        }, {
            "text_length": len(text),
            "faiss_available": faiss_success,
            "agents_planned": len(planning_result["agent_sequence"])
        })
        
        return state

    def analyze_with_faiss(state):
        logger.log_step_progress(2, 4, "Enhanced collision-aware analysis using FAISS + Qdrant")
        
        # Initialize scratchpad from planning results
        custom_prompt = state.get("custom_prompt", "")
        collections = state.get("collections", ["bundesgesetze"])
        
        # Use enhanced planner to get scratchpad
        planning_result = state.get("planning_result", {})
        if "research_mode" not in planning_result:
            # 🆕 Enhanced Fallback: Default to Deep Research Mode für O3-Enhanced Analysis
            planning_result = {
                "research_mode": "deep",  # 🔧 Changed from "standard" to "deep" 
                "collections": collections,
                "agent_sequence": state["sequence"],
                "expected_complexity": "high"  # 🔧 Enhanced complexity assessment
            }
        
        # Initialize scratchpad for collision-aware analysis
        scratchpad = AgentScratchpad(
            research_mode=planning_result.get("research_mode", "deep"),  # 🔧 Changed default to "deep"
            custom_prompt=custom_prompt,
            shared_context={
                "collections": collections,
                "expected_complexity": planning_result.get("expected_complexity", "medium"),
                "pdf_text_length": len(state.get("pdf_text", "")),
                "analysis_type": "enhanced_collision_detection"
            }
        )
        
        logger.log_agent_start("WORKFLOW", "enhanced_collision_analysis", {
            "scratchpad_initialized": True,
            "research_mode": scratchpad.research_mode,
            "collections": collections,
            "agents_planned": state["sequence"],
            "custom_prompt_provided": bool(custom_prompt)
        })
        
        # Execute agents with enhanced collision-aware analysis
        all_findings = []
        pdf_text = state.get("pdf_text", "")
        
        for i, agent_name in enumerate(state["sequence"]):
            if agent_name not in AGENT_MAP:
                logger.log_error("WORKFLOW", Exception(f"Unknown agent: {agent_name}"), {
                    "agent_name": agent_name,
                    "available_agents": list(AGENT_MAP.keys())
                })
                continue
            
            agent = AGENT_MAP[agent_name]
            
            logger.log_agent_start(agent_name.upper(), "enhanced_collision_analysis", {
                "agent_step": f"{i + 1}/{len(state['sequence'])}",
                "scratchpad_collisions": len(scratchpad.collision_findings),
                "scratchpad_insights": len(scratchpad.agent_insights),
                "research_mode": scratchpad.research_mode
            })
            
            try:
                # Use scratchpad-enabled run method
                chunk_text = pdf_text[:4000] if pdf_text else "No PDF text available"
                context_text = ""  # Will be provided by retrieval system
                
                if hasattr(agent, 'run_with_scratchpad'):
                    # Enhanced scratchpad-aware agents
                    logger.log_agent_progress(agent_name.upper(), "Using enhanced collision-aware analysis")
                    finding = agent.run_with_scratchpad(
                        chunk=chunk_text,
                        context=context_text,
                        scratchpad=scratchpad
                    )
                    
                elif hasattr(agent, 'run') and len(agent.__class__.__name__) > 10:
                    # Enhanced agents with standard run method
                    logger.log_agent_progress(agent_name.upper(), "Using enhanced agent with scratchpad support")
                    finding = agent.run(
                        chunk=chunk_text,
                        context=context_text,
                        scratchpad=scratchpad
                    )
                    
                else:
                    # Legacy agents - fallback
                    logger.log_agent_progress(agent_name.upper(), "Using legacy agent (fallback)")
                    finding = agent.run(
                        chunk=chunk_text,
                        context=context_text
                    )
                
                # Store finding
                all_findings.append(finding)
                
                logger.log_agent_output(agent_name.upper(), "enhanced_collision_analysis", {
                    "analysis_completed": True,
                    "confidence": finding.confidence,
                    "severity": finding.severity,
                    "collision_detected": bool(getattr(finding, 'collision_data', None)),
                    "scratchpad_updated": True
                })
                
            except Exception as e:
                logger.log_error(agent_name.upper(), e, {
                    "action": "enhanced_collision_analysis",
                    "agent_type": agent.__class__.__name__
                })
                
                # Create error finding
                error_finding = Finding(
                    issue=f"Agent {agent_name} analysis failed: {str(e)}",
                    confidence=0.1,
                    severity="error",
                    details={"error": str(e), "agent": agent_name}
                )
                all_findings.append(error_finding)
        
        # Store findings and scratchpad in state
        state["findings"] = all_findings
        state["scratchpad"] = scratchpad
        
        logger.log_agent_output("WORKFLOW", "enhanced_collision_analysis", {
            "total_findings": len(all_findings),
            "agents_executed": len(state["sequence"]),
            "collision_findings": len(scratchpad.collision_findings),
            "agent_insights": len(scratchpad.agent_insights),
            "analysis_completed": True
        }, {
            "successful_analyses": len([f for f in all_findings if hasattr(f, 'confidence') and f.confidence > 0]),
            "research_mode": scratchpad.research_mode,
            "architecture": "Enhanced collision-aware analysis"
        })
        
        return state

    def generate_enhanced_report(state):
        # Allow skipping report stage for evaluation/reference runs
        if state.get("skip_report"):
            logger.log_step_progress(3, 4, "Report generation skipped (evaluation mode)")
            state.setdefault("report_md", "")
            return state

        logger.log_step_progress(3, 4, "Enhanced report generation with collision dashboard")
        
        # Import dashboard here to avoid circular imports
        from tools.collision_dashboard import CollisionDashboard
        
        logger.log_agent_start("EXPLAINER", "enhanced_collision_report", {
            "total_findings": len(state["findings"]),
            "collision_findings": len(state.get("scratchpad", {}).collision_findings if hasattr(state.get("scratchpad", {}), 'collision_findings') else []),
            "task": "Generate comprehensive report with collision dashboard integration"
        })
        
        # Convert findings to proper format
        findings_list = []
        for finding in state["findings"]:
            if hasattr(finding, 'dict'):
                findings_list.append(finding.dict())
            elif isinstance(finding, dict):
                findings_list.append(finding)
            else:
                findings_list.append({
                    "issue": str(finding),
                    "confidence": 0.5,
                    "severity": "info"
                })
        
        findings_json = json.dumps(findings_list, ensure_ascii=False, indent=2)
        custom_prompt = state.get("custom_prompt", "")
        
        # Phase-1 Validation Gates (Evidence + Hierarchy) before reporting
        try:
            # Ablations via state flags (set by CLI or experiments):
            # state["ablation_disable_evidence"], state["ablation_disable_hierarchy"]
            validated_result = validate_phase1_gates(
                state.get("findings", []),
                options={
                    "disable_evidence_gate": bool(state.get("ablation_disable_evidence", False)),
                    "disable_hierarchy_gate": bool(state.get("ablation_disable_hierarchy", False)),
                },
            )
            state["validated_findings"] = validated_result.get("validated", [])
            state["blocked_findings"] = validated_result.get("blocked", [])
        except Exception as e:
            logger.log_error("VALIDATION", e, {"action": "phase1_gates"})
            state["validated_findings"] = state.get("findings", [])
            state["blocked_findings"] = []

        # Use only validated findings for reporting
        vf_json_list = []
        for vf in state["validated_findings"]:
            if hasattr(vf, 'dict'):
                vf_json_list.append(vf.dict())
            elif isinstance(vf, dict):
                vf_json_list.append(vf)
        findings_json = json.dumps(vf_json_list, ensure_ascii=False, indent=2)

        # Generate collision dashboard if scratchpad available
        dashboard_report = ""
        scratchpad = state.get("scratchpad")
        if scratchpad and hasattr(scratchpad, 'collision_findings'):
            try:
                from tools.collision_dashboard import CollisionDashboard
                dashboard = CollisionDashboard()
                dashboard_report = dashboard.generate_collision_overview(scratchpad)
                logger.log_agent_progress("EXPLAINER", "Collision dashboard generated successfully")
            except Exception as e:
                logger.log_error("EXPLAINER", e, {"action": "dashboard_generation"})
                dashboard_report = "# Dashboard-Generierung fehlgeschlagen\n\nFehler beim Erstellen des Kollisions-Dashboards."
        
        # Combine dashboard with regular findings for comprehensive report
        if dashboard_report:
            combined_input = f"COLLISION_DASHBOARD:\n{dashboard_report}\n\nDETAILED_FINDINGS:\n{findings_json}"
            logger.log_agent_progress("EXPLAINER", "Dashboard integration", 
                                    f"Integrated collision dashboard with {len(scratchpad.collision_findings) if scratchpad else 0} collision findings")
        else:
            combined_input = findings_json
        
        # Determine if web search should be used
        should_use_web = should_use_web_search_for_report(state["findings"])
        
        try:
            if should_use_web:
                logger.log_agent_progress("EXPLAINER", "Enabling web context integration", 
                                        "High-value findings detected for web enhancement")
                
                if custom_prompt:
                    logger.log_agent_progress("EXPLAINER", "Custom prompt integration", 
                                            f"Incorporating user instructions: {custom_prompt[:100]}{'...' if len(custom_prompt) > 100 else ''}")
                
                report_md = explainer.run_with_web_context(
                    combined_input, 
                    enable_web_search=True, 
                    max_web_searches=3,
                    custom_prompt=custom_prompt
                )
            else:
                if custom_prompt:
                    logger.log_agent_progress("EXPLAINER", "Custom prompt integration", 
                                            f"Incorporating user instructions: {custom_prompt[:100]}{'...' if len(custom_prompt) > 100 else ''}")
                    report_md = explainer.run_with_custom_prompt(combined_input, custom_prompt)
                else:
                    # 🆕 Always pass custom_prompt to allow O3-Enhanced activation
                    report_md = explainer.run(combined_input, custom_prompt=custom_prompt)
            
            # Add FAISS architecture note
            if state.get("faiss_available", False):
                report_md += "\n\n---\n## Technischer Hinweis\n"
                report_md += "*Diese Analyse verwendete FAISS-basierte semantische Suche für direkten PDF-Inhalt Zugriff, "
                report_md += "wodurch eine präzisere Dokumentenanalyse ohne Chunk-Iteration ermöglicht wurde.*"
            
            # Append blocked findings summary (transparency)
            blocked = state.get("blocked_findings", [])
            if blocked:
                report_md += "\n\n---\n### Validierungs-Notizen (Phase 1)\n"
                report_md += f"Es wurden {len(blocked)} Findings aufgrund fehlender Pinpoint-Zitate zurückgehalten.\n"
            state["report_md"] = report_md
            
            logger.log_agent_output("EXPLAINER", "faiss_enhanced_report", {
                "report_generated": True,
                "report_length": len(report_md),
                "findings_processed": len(state["findings"]),
                "web_enhancement_used": should_use_web,
                "faiss_enhanced": state.get("faiss_available", False),
                "custom_prompt_applied": bool(custom_prompt)
            }, {
                "input_findings": len(state["findings"]),
                "output_length": len(report_md),
                "architecture": "FAISS-enhanced"
            })
            
        except Exception as e:
            logger.log_error("EXPLAINER", e, {
                "findings_available": len(state["findings"]),
                "faiss_available": state.get("faiss_available", False)
            })
            
            state["report_md"] = f"# Fehler bei der Berichterstellung\n\nFehler: {str(e)}\n\nGefundene Findings: {len(state['findings'])}"
        
        return state

    # Build graph structure (NO CHUNK ITERATION!)
    g.add_node("preprocess", preprocess_and_load_faiss)
    g.add_node("analyze", analyze_with_faiss)  
    g.add_node("report", generate_enhanced_report)
    
    # Simple linear flow - no recursion!
    g.add_edge("preprocess", "analyze")
    g.add_edge("analyze", "report") 
    g.add_edge("report", END)
    
    g.set_entry_point("preprocess")

    return g.compile()


def should_use_web_search_for_report(findings) -> bool:
    """
    Intelligent decision on whether to use web search for report enhancement
    (Reused from original mas_graph.py)
    """
    web_beneficial_count = 0
    total_high_confidence = 0
    constitution_eu_findings = 0
    
    for finding in findings:
        # Handle both Finding objects and dicts
        if hasattr(finding, 'issue'):
            # Finding object (Pydantic model)
            issue = finding.issue.lower()
            confidence = finding.confidence
            severity = finding.severity
        elif isinstance(finding, dict):
            # Dict object (fallback)
            issue = finding.get("issue", "").lower()
            confidence = finding.get("confidence", 0.0)
            severity = finding.get("severity", "info")
        else:
            # Unknown object type - skip
            continue
        
        if confidence > 0.7:
            total_high_confidence += 1
        
        if any(term in issue for term in ["verfassung", "eu-recht", "grundrecht", "europäisch", 
                                          "richtlinie", "verordnung", "unionrecht"]):
            constitution_eu_findings += 1
            web_beneficial_count += 2
        
        if severity in ["high", "critical", "error"]:
            web_beneficial_count += 2
        
        if confidence < 0.6:
            web_beneficial_count += 1
    
    use_web = (
        web_beneficial_count >= 3 or
        constitution_eu_findings >= 2 or
        (len(findings) < 3 and constitution_eu_findings >= 1) or
        (total_high_confidence < len(findings) * 0.6)
    )
    
    logger.log_agent_reasoning("WORKFLOW", 
        f"Web search decision for report: {'ENABLED' if use_web else 'DISABLED'}",
        {
            "web_beneficial_indicators": web_beneficial_count,
            "constitution_eu_findings": constitution_eu_findings,
            "total_findings": len(findings),
            "high_confidence_findings": total_high_confidence,
            "decision_rationale": "Enhanced context for constitutional/EU law issues" if use_web else "Sufficient findings confidence"
        }
    )
    
    return use_web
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
from agents.planner_agent import PlannerAgent
from agents.base import Finding, ConfidenceMetrics
from config import TOP_K
from agents import constitution_eu_verifier as cev
from agents import collision_detector as cd
from agents import delegation_checker as dc
from agents import temporal_agent as ta
from agents import structure_agent as sa
from agents import language_reviewer as lr
from agents.explainer import ExplainerAgent
from utils.logger import logger
import json

AGENT_MAP = {
    "constitution_eu_verifier": cev.ConstitutionEUVerifier(),
    "collision_detector": cd.CollisionDetector(),
    "delegation_checker": dc.DelegationChecker(),
    "temporal_agent": ta.TemporalLogicAgent(),
    "structure_agent": sa.StructureAgent(),
    "language_reviewer": lr.LanguageReviewer(),
}

def build_faiss_graph():
    """Build enhanced workflow graph with FAISS architecture"""
    g = StateGraph(dict)

    planner = PlannerAgent()
    explainer = ExplainerAgent()

    def preprocess_and_load_faiss(state):
        logger.log_step_progress(1, 4, "Enhanced document preprocessing - PDF to FAISS vector store")
        
        logger.log_agent_start("SYSTEM", "faiss_preprocessing", {
            "pdf_path": state["pdf_path"],
            "task": "Load PDF into FAISS vector store for direct semantic search",
            "architecture": "FAISS-based (eliminates chunk iteration)"
        })
        
        pdf_path = state["pdf_path"]
        
        # Load PDF content
        logger.log_agent_progress("SYSTEM", "Loading PDF document")
        text = load_pdf(pdf_path)
        
        # Load PDF into FAISS vector store with persistence
        logger.log_agent_progress("SYSTEM", "Creating persistent FAISS vector store for semantic search")
        faiss_success = load_pdf_to_faiss(text, pdf_path)
        
        # Verify FAISS is actually loaded and persistent
        if faiss_success:
            faiss_status = get_faiss_status()
            logger.log_agent_progress("SYSTEM", "FAISS persistency verification", 
                                    f"Loaded: {faiss_status['is_loaded']}, Documents: {faiss_status['documents_count']}")
            
            # Double-check with is_faiss_loaded for reliability
            faiss_success = is_faiss_loaded()
        
        if not faiss_success:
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
        base_task = "Analyse Gesetzesentwurf auf Verfassungs- und EU-Rechtskonformität mit direkter PDF-Suche"
        
        if custom_prompt:
            enhanced_task = f"{base_task}\n\nSpezifische Benutzeranweisungen: {custom_prompt}"
            logger.log_agent_progress("PLANNER", "Custom instructions integration", 
                                    f"Planning with user focus: {custom_prompt[:100]}{'...' if len(custom_prompt) > 100 else ''}")
        else:
            enhanced_task = base_task
        
        logger.log_agent_progress("PLANNER", "Enhanced planning with FAISS architecture")
        planning_result = planner.plan_comprehensive(
            task=enhanced_task,
            document_preview=text[:3000] if text else None,
            custom_prompt=custom_prompt
        )
        
        # Store planning results
        state["sequence"] = planning_result["agent_sequence"]
        state["collections"] = planning_result["collections"]
        state["collection_weights"] = planning_result["collection_weights"]
        state["planning_reasoning"] = planning_result["reasoning"]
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
        logger.log_step_progress(2, 4, "Direct semantic analysis using FAISS + Qdrant comparison")
        
        # Verify FAISS persistence at workflow start
        current_faiss_status = is_faiss_loaded()
        detailed_status = get_faiss_status()
        
        logger.log_agent_start("WORKFLOW", "faiss_based_analysis", {
            "faiss_available_state": state.get("faiss_available", False),
            "faiss_currently_loaded": current_faiss_status,
            "planned_agents": state["sequence"],
            "selected_collections": state["collections"],
            "analysis_strategy": "Direct semantic search + Qdrant comparison",
            "faiss_detailed_status": detailed_status
        })
        
        # Update state with current FAISS status
        state["faiss_available"] = current_faiss_status
        state["faiss_status"] = detailed_status
        
        # Validate collections
        collections = state.get("collections", ["bundesgesetze"])
        collection_weights = state.get("collection_weights", {})
        collection_status = validate_collection_access(collections)
        available_collections = [col for col, available in collection_status.items() if available]
        
        if not available_collections:
            logger.log_error("WORKFLOW", Exception("No collections available"), {
                "requested_collections": collections,
                "fallback_action": "use_default_collection"
            })
            available_collections = ["bundesgesetze"]
        
        custom_prompt = state.get("custom_prompt", "")
        
        # Execute agents with FAISS-based analysis
        all_findings = []
        
        for i, agent_name in enumerate(state["sequence"]):
            agent = AGENT_MAP[agent_name]
            
            # Verify FAISS availability for each agent
            agent_faiss_available = is_faiss_loaded()
            
            logger.log_agent_start(agent_name.upper(), "faiss_based_analysis", {
                "agent_step": f"{i + 1}/{len(state['sequence'])}",
                "faiss_available_state": state.get("faiss_available", False),
                "faiss_currently_loaded": agent_faiss_available,
                "collections": available_collections,
                "custom_instructions_provided": bool(custom_prompt)
            })
            
            try:
                if hasattr(agent, 'run_with_faiss') and agent_faiss_available:
                    # Use FAISS-enhanced analysis
                    logger.log_agent_progress(agent_name.upper(), "Using FAISS-based semantic search")
                    finding = agent.run_with_faiss(
                        collections=available_collections,
                        collection_weights=collection_weights,
                        custom_prompt=custom_prompt
                    )
                    
                elif hasattr(agent, 'run_with_pdf_comparison') and agent_faiss_available:
                    # Use direct PDF comparison
                    logger.log_agent_progress(agent_name.upper(), "Using direct PDF-to-Qdrant comparison")
                    finding = agent.run_with_pdf_comparison(
                        pdf_text=state["pdf_text"],
                        collections=available_collections,
                        custom_prompt=custom_prompt
                    )
                    
                elif hasattr(agent, 'run_with_custom_prompt') and custom_prompt:
                    # Use custom prompt with full PDF text as context
                    logger.log_agent_progress(agent_name.upper(), "Using custom prompt analysis")
                    finding = agent.run_with_custom_prompt(
                        state["pdf_text"][:5000],  # Use beginning of PDF as "chunk"
                        context="",  # No additional context needed
                        custom_prompt=custom_prompt
                    )
                    
                else:
                    # Standard analysis with PDF text
                    logger.log_agent_progress(agent_name.upper(), "Using standard analysis")
                    finding = agent.run(
                        state["pdf_text"][:3000],  # Use beginning of PDF
                        context=""
                    )
                
                # Convert finding to dict and store
                finding_dict = finding.dict() if hasattr(finding, 'dict') else finding
                all_findings.append(finding_dict)
                
                logger.log_agent_output(agent_name.upper(), "faiss_based_analysis", {
                    "finding_generated": True,
                    "confidence": finding_dict.get("confidence", 0.0) if isinstance(finding_dict, dict) else 0.0,
                    "analysis_method": "faiss_based" if agent_faiss_available else "standard",
                    "faiss_persistent": agent_faiss_available
                }, {
                    "faiss_enhanced": agent_faiss_available,
                    "custom_prompt_applied": bool(custom_prompt)
                })
                
            except Exception as e:
                logger.log_error(agent_name.upper(), e, {
                    "faiss_available_state": state.get("faiss_available", False),
                    "faiss_currently_loaded": agent_faiss_available,
                    "collections_used": available_collections,
                    "custom_prompt_provided": bool(custom_prompt),
                    "faiss_status": get_faiss_status()
                })
                
                # Create fallback finding
                fallback_finding = {
                    "issue": f"Error in {agent_name} analysis: {str(e)}",
                    "confidence": 0.0,
                    "severity": "error",
                    "norm_refs": []
                }
                all_findings.append(fallback_finding)
        
        state["findings"] = all_findings
        
        logger.log_agent_output("WORKFLOW", "faiss_based_analysis", {
            "total_findings": len(all_findings),
            "agents_executed": len(state["sequence"]),
            "faiss_enhanced": state.get("faiss_available", False),
            "analysis_completed": True
        }, {
            "successful_analyses": len([f for f in all_findings if f.get("confidence", 0) > 0]),
            "avg_confidence": sum(f.get("confidence", 0) for f in all_findings) / len(all_findings) if all_findings else 0,
            "architecture": "FAISS-based direct search"
        })
        
        return state

    def generate_enhanced_report(state):
        logger.log_step_progress(3, 4, "Enhanced report generation with FAISS insights")
        
        logger.log_agent_start("EXPLAINER", "faiss_enhanced_report", {
            "total_findings": len(state["findings"]),
            "faiss_available": state.get("faiss_available", False),
            "task": "Generate comprehensive report with direct PDF analysis insights"
        })
        
        findings_json = json.dumps(state["findings"], ensure_ascii=False, indent=2)
        custom_prompt = state.get("custom_prompt", "")
        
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
                    findings_json, 
                    enable_web_search=True, 
                    max_web_searches=3,
                    custom_prompt=custom_prompt
                )
            else:
                if custom_prompt:
                    logger.log_agent_progress("EXPLAINER", "Custom prompt integration", 
                                            f"Incorporating user instructions: {custom_prompt[:100]}{'...' if len(custom_prompt) > 100 else ''}")
                    report_md = explainer.run_with_custom_prompt(findings_json, custom_prompt)
                else:
                    report_md = explainer.run(findings_json)
            
            # Add FAISS architecture note
            if state.get("faiss_available", False):
                report_md += "\n\n---\n## Technischer Hinweis\n"
                report_md += "*Diese Analyse verwendete FAISS-basierte semantische Suche für direkten PDF-Inhalt Zugriff, "
                report_md += "wodurch eine präzisere Dokumentenanalyse ohne Chunk-Iteration ermöglicht wurde.*"
            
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


def should_use_web_search_for_report(findings: List[Dict]) -> bool:
    """
    Intelligent decision on whether to use web search for report enhancement
    (Reused from original mas_graph.py)
    """
    web_beneficial_count = 0
    total_high_confidence = 0
    constitution_eu_findings = 0
    
    for finding in findings:
        issue = finding.get("issue", "").lower()
        confidence = finding.get("confidence", 0.0)
        severity = finding.get("severity", "info")
        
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
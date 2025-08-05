from langgraph.graph import StateGraph, END
from typing import Dict, List, Any, Optional, Tuple, TypedDict
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import retrieval as retr
from tools.retrieval import validate_collection_access, get_available_collections
from tools.pdf_loader import load_pdf
from tools.chunker import chunk_text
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

def build_graph():
    g = StateGraph(dict)

    planner = PlannerAgent()
    explainer = ExplainerAgent()

    def preprocess(state):
        logger.log_step_progress(1, 4, "Document preprocessing - Loading and chunking PDF")
        
        logger.log_agent_start("SYSTEM", "preprocess", {
            "pdf_path": state["pdf_path"],
            "task": "Load PDF and create intelligent chunks"
        })
        
        pdf_path = state["pdf_path"]
        
        logger.log_agent_progress("SYSTEM", "Loading PDF document")
        text = load_pdf(pdf_path)
        
        logger.log_agent_progress("SYSTEM", "Creating intelligent text chunks")
        chunks = chunk_text(text)
        state["chunks"] = chunks
        
        logger.log_agent_progress("PLANNER", "Comprehensive planning: collections + agent sequence")
        logger.log_agent_start("PLANNER", "comprehensive_planning", {
            "task": "Analyze law draft and determine optimal collections and agent sequence",
            "available_agents": list(AGENT_MAP.keys()),
            "document_preview": text[:2000] if text else ""
        })
        
        # Use comprehensive planning with document preview
        planning_result = planner.plan_comprehensive(
            task="Analyse Gesetzesentwurf auf Verfassungs- und EU-Rechtskonformität",
            document_preview=text[:3000] if text else None
        )
        
        # Store planning results in state
        state["sequence"] = planning_result["agent_sequence"]
        state["collections"] = planning_result["collections"]
        state["collection_weights"] = planning_result["collection_weights"]
        state["planning_reasoning"] = planning_result["reasoning"]
        state["findings"] = []
        state["feedback_loops"] = {}  # Track feedback between agents
        
        logger.log_agent_output("PLANNER", "comprehensive_planning", {
            "planned_sequence": planning_result["agent_sequence"],
            "selected_collections": planning_result["collections"],
            "collection_weights": planning_result["collection_weights"],
            "total_agents": len(planning_result["agent_sequence"]),
            "reasoning": planning_result["reasoning"]
        })
        
        output_data = {
            "pdf_text_length": len(text),
            "chunks_created": len(chunks),
            "planned_sequence": planning_result["agent_sequence"],
            "selected_collections": planning_result["collections"],
            "collection_weights": planning_result["collection_weights"],
            "chunk_preview": chunks[0]["text"][:200] + "..." if chunks and len(chunks[0]["text"]) > 200 else chunks[0]["text"] if chunks else "No content"
        }
        
        logger.log_agent_output("SYSTEM", "preprocess", output_data, {
            "text_length": len(text),
            "chunks_count": len(chunks),
            "avg_chunk_size": len(text) // len(chunks) if chunks else 0,
            "agents_planned": len(planning_result["agent_sequence"])
        })
        
        return state

    g.add_node("preprocess", preprocess)

    def analyse_chunk(state):
        idx = state.get("idx", 0)
        chunks = state["chunks"]
        total_chunks = len(chunks)
        
        if idx >= total_chunks:
            return state  # no more

        logger.log_step_progress(2 + idx, 2 + total_chunks, f"Analyzing chunk {idx + 1}/{total_chunks}")
        
        chunk_obj = chunks[idx]
        chunk_text = chunk_obj["text"]
        
        logger.log_agent_start("WORKFLOW", "enhanced_chunk_analysis", {
            "chunk_index": idx + 1,
            "total_chunks": total_chunks,
            "chunk_preview": chunk_text[:200] + "..." if len(chunk_text) > 200 else chunk_text,
            "planned_agents": state["sequence"],
            "selected_collections": state["collections"],
            "collection_weights": state["collection_weights"]
        })
        
        # Enhanced context retrieval using planned collections
        collections = state.get("collections", ["bundesgesetze"])
        collection_weights = state.get("collection_weights", {})
        
        # Validate collection access before proceeding
        collection_status = validate_collection_access(collections)
        available_collections = [col for col, available in collection_status.items() if available]
        
        if not available_collections:
            logger.log_error("WORKFLOW", Exception("No collections available"), {
                "requested_collections": collections,
                "collection_status": collection_status,
                "fallback_action": "use_default_collection"
            })
            available_collections = ["bundesgesetze"]  # Fallback
        
        if len(available_collections) < len(collections):
            logger.log_agent_progress("WORKFLOW", "Collection access warning", 
                                    f"Some collections unavailable. Using: {available_collections} instead of {collections}")
        
        logger.log_agent_progress("WORKFLOW", "Enhanced context retrieval", 
                                f"Using collections: {available_collections} with weights: {collection_weights}")
        
        # Use dual collection search with validated collections
        try:
            retrieved = retr.dual_collection_search(
                query=chunk_text,
                collections=available_collections,
                top_k=TOP_K,
                collection_weights=collection_weights
            )
        except Exception as e:
            logger.log_error("WORKFLOW", e, {
                "collections": available_collections,
                "fallback_action": "use_legacy_hybrid_search"
            })
            # Fallback to legacy search
            retrieved = retr.hybrid_search(chunk_text)
        
        context = "\n\n".join([r["content"] for r in retrieved if r.get("content")])
        
        logger.log_agent_progress("WORKFLOW", "Context preparation", 
                                f"Retrieved {len(retrieved)} documents from {len(set(r.get('source_collection', 'unknown') for r in retrieved))} collections")
        
        # Enhanced agent execution with feedback loops
        chunk_findings = []
        feedback_context = {}  # Store context for feedback loops
        
        for i, agent_name in enumerate(state["sequence"]):
            agent = AGENT_MAP[agent_name]
            
            logger.log_agent_start(agent_name.upper(), "analysis", {
                "chunk_index": idx + 1,
                "agent_step": f"{i + 1}/{len(state['sequence'])}",
                "chunk_preview": chunk_text[:150],
                "context_size": len(context),
                "feedback_available": bool(feedback_context)
            })
            
            try:
                # Enhanced agent execution with new capabilities
                if hasattr(agent, 'run_with_collections') and agent_name == "constitution_eu_verifier":
                    # Use enhanced constitution verifier with dual collections
                    finding, search_context = agent.run_with_collections(
                        chunk_text, 
                        collections, 
                        collection_weights
                    )
                    feedback_context[agent_name] = {
                        "finding": finding,
                        "search_context": search_context,
                        "agent": agent
                    }
                else:
                    # Standard agent execution
                    finding = agent.run(chunk_text, context)
                    feedback_context[agent_name] = {
                        "finding": finding,
                        "agent": agent
                    }
                
                # Check for feedback loop needs
                if finding.confidence_metrics and finding.confidence_metrics.needs_additional_sources:
                    logger.log_agent_progress(agent_name.upper(), "Low confidence detected", 
                                            f"Confidence: {finding.confidence_metrics.overall_confidence:.2f}")
                    
                    # Trigger feedback loops for specific agents
                    if agent_name in ["collision_detector", "delegation_checker"]:
                        enhanced_finding = _execute_feedback_loop(
                            agent_name, finding, chunk_text, feedback_context, state
                        )
                        if enhanced_finding:
                            finding = enhanced_finding
                            logger.log_agent_progress(agent_name.upper(), "Feedback loop completed", 
                                                    f"Enhanced confidence: {finding.confidence}")

                finding_dict = finding.dict()
                chunk_findings.append(finding_dict)
                state["findings"].append(finding_dict)
                
                # Log enhanced output with confidence metrics
                output_data = {
                    "finding": {
                        "issue": finding_dict.get("issue", "No issue detected"),
                        "confidence": finding_dict.get("confidence", 0.0),
                        "severity": finding_dict.get("severity", "info"),
                        "norm_refs": finding_dict.get("norm_refs", [])
                    }
                }
                
                # Add confidence metrics if available
                if finding.confidence_metrics:
                    output_data["confidence_metrics"] = {
                        "overall_confidence": finding.confidence_metrics.overall_confidence,
                        "factors": finding.confidence_metrics.factors,
                        "needs_additional_sources": finding.confidence_metrics.needs_additional_sources,
                        "recommended_actions": finding.confidence_metrics.recommended_actions
                    }
                
                logger.log_agent_output(agent_name.upper(), "analysis", output_data, {
                    "confidence_level": finding_dict.get("confidence", 0.0),
                    "references_found": len(finding_dict.get("norm_refs", [])),
                    "issue_detected": bool(finding_dict.get("issue")),
                    "feedback_loop_used": agent_name in state.get("feedback_loops", {})
                })
                
            except Exception as e:
                logger.log_error(agent_name.upper(), e, {
                    "chunk_index": idx + 1,
                    "chunk_preview": chunk_text[:100],
                    "context_available": bool(context),
                    "collections_used": collections
                })
                # Create fallback finding
                fallback_finding = {
                    "issue": f"Error in {agent_name} analysis: {str(e)}",
                    "confidence": 0.0,
                    "severity": "error",
                    "norm_refs": []
                }
                chunk_findings.append(fallback_finding)
                state["findings"].append(fallback_finding)
        
        # advance index
        state["idx"] = idx + 1
        
        logger.log_agent_output("WORKFLOW", "enhanced_chunk_analysis", {
            "chunk_completed": idx + 1,
            "findings_generated": len(chunk_findings),
            "total_findings_so_far": len(state["findings"]),
            "progress": f"{idx + 1}/{total_chunks} chunks completed",
            "feedback_loops_used": len(state.get("feedback_loops", {})),
            "collections_utilized": collections
        }, {
            "chunk_processing_time": "measured_per_agent",
            "agents_executed": len(state["sequence"]),
            "successful_analyses": len([f for f in chunk_findings if f.get("confidence", 0) > 0]),
            "avg_confidence": sum(f.get("confidence", 0) for f in chunk_findings) / len(chunk_findings) if chunk_findings else 0
        })
        
        return state

    def _execute_feedback_loop(agent_name: str, finding: Finding, chunk_text: str, 
                              feedback_context: Dict, state: Dict) -> Finding:
        """Execute feedback loop between agents for low confidence findings"""
        try:
            # Initialize feedback tracking
            if "feedback_loops" not in state:
                state["feedback_loops"] = {}
            
            feedback_key = f"{agent_name}_to_constitution_eu_verifier"
            
            # Check if constitution_eu_verifier is available
            if "constitution_eu_verifier" not in feedback_context:
                logger.log_agent_progress(agent_name.upper(), "Feedback loop skipped", 
                                        "Constitution verifier not available in current context")
                return None
            
            constitution_agent = feedback_context["constitution_eu_verifier"]["agent"]
            
            logger.log_agent_start(agent_name.upper(), "feedback_loop", {
                "target_agent": "constitution_eu_verifier",
                "original_confidence": finding.confidence,
                "reason": "Low confidence, requesting additional EU law context"
            })
            
            # Request additional EU law context
            additional_context = constitution_agent.request_additional_eu_law_context(
                chunk_text, 
                finding.confidence
            )
            
            if additional_context:
                # Re-run agent with enhanced context
                logger.log_agent_progress(agent_name.upper(), "Re-analyzing with enhanced EU context")
                
                original_agent = feedback_context[agent_name]["agent"]
                enhanced_context = feedback_context[agent_name].get("original_context", "") + "\n\n" + additional_context
                
                enhanced_finding = original_agent.run(chunk_text, enhanced_context)
                
                # Track feedback loop usage
                state["feedback_loops"][feedback_key] = {
                    "original_confidence": finding.confidence,
                    "enhanced_confidence": enhanced_finding.confidence,
                    "improvement": enhanced_finding.confidence - finding.confidence,
                    "additional_context_length": len(additional_context)
                }
                
                logger.log_agent_output(agent_name.upper(), "feedback_loop", {
                    "feedback_successful": True,
                    "confidence_improvement": enhanced_finding.confidence - finding.confidence,
                    "original_confidence": finding.confidence,
                    "enhanced_confidence": enhanced_finding.confidence
                })
                
                return enhanced_finding
            else:
                logger.log_agent_progress(agent_name.upper(), "Feedback loop completed", 
                                        "No additional context available")
                return None
                
        except Exception as e:
            logger.log_error(agent_name.upper(), e, {
                "feedback_loop": feedback_key,
                "action": "feedback_loop_execution"
            })
            return None

    g.add_node("analyse", analyse_chunk)

    def has_more_chunks(state):
        return state.get("idx", 0) < len(state["chunks"])

    g.add_edge("preprocess", "analyse")
    
    g.add_conditional_edges(
        "analyse",
        has_more_chunks,
        {
            True: "analyse",
            False: "summarise"
        }
    )

    def summarise(state):
        total_chunks = len(state["chunks"])
        logger.log_step_progress(2 + total_chunks + 1, 2 + total_chunks + 2, "Final report generation")
        
        logger.log_agent_start("EXPLAINER", "report_generation", {
            "total_findings": len(state["findings"]),
            "chunks_analyzed": total_chunks,
            "task": "Generate comprehensive markdown report from all findings"
        })
        
        logger.log_agent_reasoning("EXPLAINER", 
            "Synthesizing all agent findings into a comprehensive legislative analysis report",
            {
                "findings_count": len(state["findings"]),
                "analysis_scope": "Complete document analysis",
                "output_format": "Structured markdown report",
                "synthesis_method": "LLM-based summarization and analysis"
            }
        )
        
        findings_json = json.dumps(state["findings"], ensure_ascii=False, indent=2)
        
        try:
            report_md = explainer.run(findings_json)
            state["report_md"] = report_md
            
            logger.log_agent_output("EXPLAINER", "report_generation", {
                "report_generated": True,
                "report_length": len(report_md),
                "findings_processed": len(state["findings"]),
                "report_preview": report_md[:300] + "..." if len(report_md) > 300 else report_md
            }, {
                "input_findings": len(state["findings"]),
                "output_length": len(report_md),
                "processing_successful": True
            })
            
        except Exception as e:
            logger.log_error("EXPLAINER", e, {
                "findings_available": len(state["findings"]),
                "findings_json_length": len(findings_json)
            })
            # Create fallback report
            state["report_md"] = f"# Fehler bei der Berichterstellung\n\nFehler: {str(e)}\n\nGefundene Findings: {len(state['findings'])}"
        
        return state

    g.add_node("summarise", summarise)
    g.add_edge("summarise", END)
    
    g.set_entry_point("preprocess")

    return g.compile()

from langgraph.graph import StateGraph, END
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import retrieval as retr
from tools.pdf_loader import load_pdf
from tools.chunker import chunk_text
from agents.planner_agent import PlannerAgent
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
        
        logger.log_agent_progress("PLANNER", "Planning agent sequence for analysis")
        logger.log_agent_start("PLANNER", "sequence_planning", {
            "task": "Analyze law draft and determine optimal agent sequence",
            "available_agents": list(AGENT_MAP.keys())
        })
        
        # decide agent sequence once
        sequence = planner.run("Analyse Gesetzesentwurf")
        state["sequence"] = sequence
        state["findings"] = []
        
        logger.log_agent_output("PLANNER", "sequence_planning", {
            "planned_sequence": sequence,
            "total_agents": len(sequence),
            "reasoning": "Optimal sequence for comprehensive legislative analysis"
        })
        
        output_data = {
            "pdf_text_length": len(text),
            "chunks_created": len(chunks),
            "planned_sequence": sequence,
            "chunk_preview": chunks[0]["text"][:200] + "..." if chunks and len(chunks[0]["text"]) > 200 else chunks[0]["text"] if chunks else "No content"
        }
        
        logger.log_agent_output("SYSTEM", "preprocess", output_data, {
            "text_length": len(text),
            "chunks_count": len(chunks),
            "avg_chunk_size": len(text) // len(chunks) if chunks else 0,
            "agents_planned": len(sequence)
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
        
        logger.log_agent_start("WORKFLOW", "chunk_analysis", {
            "chunk_index": idx + 1,
            "total_chunks": total_chunks,
            "chunk_preview": chunk_text[:200] + "..." if len(chunk_text) > 200 else chunk_text,
            "planned_agents": state["sequence"]
        })
        
        # Retrieve relevant context using hybrid search
        retrieved = retr.hybrid_search(chunk_text)
        context = "\n\n".join([r["content"] for r in retrieved if r.get("content")])
        
        logger.log_agent_progress("WORKFLOW", "Context preparation", 
                                f"Retrieved {len(retrieved)} relevant legal documents")
        
        # run sequence of agents
        chunk_findings = []
        for i, agent_name in enumerate(state["sequence"]):
            agent = AGENT_MAP[agent_name]
            
            logger.log_agent_start(agent_name.upper(), "analysis", {
                "chunk_index": idx + 1,
                "agent_step": f"{i + 1}/{len(state['sequence'])}",
                "chunk_preview": chunk_text[:150],
                "context_size": len(context)
            })
            
            logger.log_agent_reasoning(agent_name.upper(), 
                f"Analyzing chunk {idx + 1} for {agent_name} specific issues using retrieved legal context",
                {
                    "agent_focus": agent_name,
                    "chunk_length": len(chunk_text),
                    "context_sources": len(retrieved),
                    "analysis_method": "LLM-based legal analysis with context"
                }
            )
            
            try:
                finding = agent.run(chunk_text, context)
                finding_dict = finding.dict()
                chunk_findings.append(finding_dict)
                state["findings"].append(finding_dict)
                
                logger.log_agent_output(agent_name.upper(), "analysis", {
                    "finding": {
                        "issue": finding_dict.get("issue", "No issue detected"),
                        "confidence": finding_dict.get("confidence", 0.0),
                        "severity": finding_dict.get("severity", "info"),
                        "norm_refs": finding_dict.get("norm_refs", [])
                    }
                }, {
                    "confidence_level": finding_dict.get("confidence", 0.0),
                    "references_found": len(finding_dict.get("norm_refs", [])),
                    "issue_detected": bool(finding_dict.get("issue"))
                })
                
            except Exception as e:
                logger.log_error(agent_name.upper(), e, {
                    "chunk_index": idx + 1,
                    "chunk_preview": chunk_text[:100],
                    "context_available": bool(context)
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
        
        logger.log_agent_output("WORKFLOW", "chunk_analysis", {
            "chunk_completed": idx + 1,
            "findings_generated": len(chunk_findings),
            "total_findings_so_far": len(state["findings"]),
            "progress": f"{idx + 1}/{total_chunks} chunks completed"
        }, {
            "chunk_processing_time": "measured_per_agent",
            "agents_executed": len(state["sequence"]),
            "successful_analyses": len([f for f in chunk_findings if f.get("confidence", 0) > 0])
        })
        
        return state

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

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
        pdf_path = state["pdf_path"]
        text = load_pdf(pdf_path)
        chunks = chunk_text(text)
        state["chunks"] = chunks
        # decide agent sequence once
        state["sequence"] = planner.run("Analyse Gesetzesentwurf")
        state["findings"] = []
        return state

    g.add_node("preprocess", preprocess)

    def analyse_chunk(state):
        idx = state.get("idx", 0)
        chunks = state["chunks"]
        if idx >= len(chunks):
            return state  # no more

        chunk_obj = chunks[idx]
        chunk_text = chunk_obj["text"]
        retrieved = retr.hybrid_search(chunk_text)
        context = "\n\n".join([r["content"] for r in retrieved])
        # run sequence of agents
        for agent_name in state["sequence"]:
            agent = AGENT_MAP[agent_name]
            finding = agent.run(chunk_text, context)
            state["findings"].append(finding.dict())
        # advance index
        state["idx"] = idx + 1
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
        findings_json = json.dumps(state["findings"], ensure_ascii=False, indent=2)
        report_md = explainer.run(findings_json)
        state["report_md"] = report_md
        return state

    g.add_node("summarise", summarise)
    g.add_edge("summarise", END)
    
    g.set_entry_point("preprocess")

    return g.compile()

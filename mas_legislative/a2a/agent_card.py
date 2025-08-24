from typing import Any, Dict


def get_agent_card() -> Dict[str, Any]:
    return {
        "a2a_version": "0.2.2",
        "id": "mas_legislative",
        "name": "MAS Legislative Analysis Agent",
        "description": "O3-enhanced multi-agent legislative analysis (DE/EU) with FAISS/Qdrant/Tavily.",
        "endpoints": {
            "rpc": {"url": "/a2a", "protocol": "jsonrpc-2.0", "methods": [
                "tasks.create", "tasks.get", "messages.list", "artifacts.list", "artifacts.get", "settings.get", "settings.set"
            ]},
            "events": {"url": "/a2a/events/{task_id}", "protocol": "sse"}
        },
        "capabilities": {
            "inputs": ["pdf", "prompt"],
            "artifacts": ["report.md", "report.pdf", "audit.jsonl", "eval.csv.row"],
            "telemetry": ["logs", "metrics", "guidance", "confidence_breakdown"]
        },
        "auth": {"type": "bearer"}
    }



"""
Cross-Agent Learning Agent for MAS Legislative System

This agent coordinates learning between different specialized agents,
sharing insights, patterns, and successful strategies to improve
collective performance and reduce redundancy.
"""

import json
import logging
import os
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime, timedelta
from collections import defaultdict, Counter
import numpy as np

from mas_legislative.agents.base import BaseAgent, Finding
from mas_legislative.utils.logger import logger
from mas_legislative.config import (
    CROSS_AGENT_LEARNING_ENABLED,
    LEARNING_MEMORY_SIZE,
    PATTERN_DETECTION_THRESHOLD,
    STRATEGY_SHARING_ENABLED,
    COLLECTIVE_IMPROVEMENT_TRACKING,
    ENABLE_CAL_LLM,
    CAL_LLM_MODEL,
    CAL_LLM_TEMPERATURE,
    OPENAI_API_KEY,
)
from mas_legislative.tools.memory_store import get_memory  # Qdrant-backed semantic/episodic/procedural

# LCEL Imports for Enhanced Chain Composition
from langchain_core.runnables import (
    RunnableBranch, 
    RunnablePassthrough, 
    RunnableParallel, 
    RunnableLambda
)

class CrossAgentLearner(BaseAgent):
    """
    Cross-Agent Learning Agent that coordinates learning between specialized agents.
    
    Responsibilities:
    1. Pattern Detection: Identify successful strategies and common failure modes
    2. Strategy Sharing: Distribute effective approaches across agents
    3. Collective Improvement: Track and optimize system-wide performance
    4. Knowledge Synthesis: Combine insights from multiple agents
    5. Adaptive Coordination: Adjust agent interactions based on performance
    """
    
    def __init__(self):
        super().__init__()
        self.agent_name = "CROSS_AGENT_LEARNER"
        self._mem = None  # lazy memory handle
        
        # Learning memory for storing patterns and strategies
        self.learning_memory = {
            "successful_strategies": {},
            "failure_patterns": {},
            "agent_performance": defaultdict(list),
            "strategy_effectiveness": defaultdict(list),
            "collaboration_patterns": defaultdict(list),
            "knowledge_synthesis": {}
        }
        
        # Performance tracking
        self.performance_metrics = {
            "total_learning_cycles": 0,
            "strategies_shared": 0,
            "patterns_detected": 0,
            "collective_improvements": 0
        }
        
        # Initialize learning if enabled
        if int(CROSS_AGENT_LEARNING_ENABLED) == 1:
            self._initialize_learning_system()

    # Satisfy BaseAgent abstract interface; CAL is not used as a content agent
    def run(self, *args, **kwargs):  # type: ignore[override]
        """No-op run to satisfy abstract base contract.
        Returns a minimal status dict so this class can be instantiated anywhere.
        """
        return {"status": "online_learning_ready"}
    
    def _initialize_learning_system(self):
        """Initialize the cross-agent learning system."""
        logger.log_agent_start(self.agent_name, "learning_system_init", {
            "memory_size": LEARNING_MEMORY_SIZE,
            "pattern_threshold": PATTERN_DETECTION_THRESHOLD,
            "strategy_sharing": STRATEGY_SHARING_ENABLED
        })
        
        # Load existing learning data if available
        self._load_learning_data()
        # Option B: Restore persisted learning snapshot from procedural memory
        try:
            mem = self._memory()
            persisted = mem.procedural.get("cal/learning_memory", {}) or {}
            if isinstance(persisted, dict) and persisted:
                self._merge_learning_memory(persisted)
                logger.log_agent_progress(self.agent_name, "learning_memory_restored", {
                    "successful_strategies": len((self.learning_memory.get("successful_strategies") or {}).keys()),
                    "failure_patterns": len((self.learning_memory.get("failure_patterns") or {}).keys()),
                    "agents": len((self.learning_memory.get("agent_performance") or {}).keys())
                })
        except Exception:
            pass
    
    def analyze_agent_performance(self, agent_name: str, findings: List[Finding], 
                                context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Analyze performance of a specific agent and extract learning insights.
        
        Args:
            agent_name: Name of the agent being analyzed
            findings: List of findings produced by the agent
            context: Context information about the analysis
            
        Returns:
            Dict containing performance analysis and learning insights
        """
        if not findings:
            return {"status": "no_findings", "insights": []}
        
        # Analyze finding quality
        quality_metrics = self._analyze_finding_quality(findings)
        
        # Extract successful patterns
        success_patterns = self._extract_success_patterns(findings, context)
        
        # Identify failure modes
        failure_modes = self._identify_failure_modes(findings, context)
        
        # Calculate performance score
        performance_score = self._calculate_performance_score(quality_metrics, success_patterns, failure_modes)
        
        # Store in learning memory
        self._store_agent_performance(agent_name, performance_score, quality_metrics, success_patterns, failure_modes)
        
        analysis_result = {
            "agent_name": agent_name,
            "performance_score": performance_score,
            "quality_metrics": quality_metrics,
            "success_patterns": success_patterns,
            "failure_modes": failure_modes,
            "timestamp": datetime.now().isoformat(),
            "context": context
        }

        # Persist to long-term semantic + episodic memory
        try:
            self._persist_learning_to_memory(agent_name, findings, analysis_result)
        except Exception:
            pass
        # Persist snapshot to procedural memory for reuse by future CAL instances
        try:
            mem = self._memory()
            mem.procedural.set("cal/learning_memory", self.learning_memory)
            logger.log_agent_progress(self.agent_name, "learning_memory_snapshot", {
                "successful_strategies": len((self.learning_memory.get("successful_strategies") or {}).keys()),
                "failure_patterns": len((self.learning_memory.get("failure_patterns") or {}).keys()),
                "agents": len((self.learning_memory.get("agent_performance") or {}).keys())
            })
        except Exception:
            pass
        # Decrement bootstrap runs after each analysis
        try:
            mem = self._memory()
            runs_left = int(mem.procedural.get("cal/bootstrap_runs_left", 0) or 0)
            if runs_left > 0:
                mem.procedural.set("cal/bootstrap_runs_left", max(0, runs_left - 1))
                logger.log_agent_progress(self.agent_name, "bootstrap_progress", {"runs_left": max(0, runs_left - 1)})
        except Exception:
            pass
        
        logger.log_agent_progress(self.agent_name, "performance_analysis_complete", {
            "agent": agent_name,
            "score": performance_score,
            "patterns_found": len(success_patterns),
            "failures_identified": len(failure_modes)
        })
        
        return analysis_result
    
    def _analyze_finding_quality(self, findings: List[Finding]) -> Dict[str, Any]:
        """Analyze the quality of findings based on multiple criteria."""
        if not findings:
            return {}
        
        quality_metrics = {
            "total_findings": len(findings),
            "avg_confidence": 0.0,
            "citation_coverage": 0.0,
            "legal_consistency": 0.0,
            "remedy_appropriateness": 0.0
        }
        
        # Helper to access fields on dicts or pydantic objects
        def _get(f, key, default=None):
            try:
                if isinstance(f, dict):
                    return f.get(key, default)
                return getattr(f, key, default)
            except Exception:
                return default

        # Calculate average confidence
        confidences = []
        for f in findings:
            val = _get(f, 'confidence')
            confidences.append(val if isinstance(val, (int, float)) else 0.0)
        if confidences:
            quality_metrics["avg_confidence"] = sum(confidences) / len(confidences)
        
        # Calculate citation coverage
        findings_with_citations = []
        for f in findings:
            cits = _get(f, 'citations', []) or []
            if isinstance(cits, list) and len(cits) > 0:
                findings_with_citations.append(f)
        quality_metrics["citation_coverage"] = len(findings_with_citations) / len(findings)
        
        # Assess legal consistency (basic heuristic)
        consistent_findings = 0
        for finding in findings:
            if _get(finding, 'hierarchy') and _get(finding, 'remedy'):
                consistent_findings += 1
        
        quality_metrics["legal_consistency"] = consistent_findings / len(findings)
        
        # Assess remedy appropriateness
        appropriate_remedies = 0
        for finding in findings:
            remedy = _get(finding, 'remedy')
            if remedy in ['amend', 'repeal', 'clarify', 'enforce']:
                appropriate_remedies += 1
        
        quality_metrics["remedy_appropriateness"] = appropriate_remedies / len(findings)
        
        return quality_metrics
    
    def _extract_success_patterns(self, findings: List[Finding], context: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract patterns from successful findings."""
        success_patterns = []
        
        def _get(f, key, default=None):
            try:
                if isinstance(f, dict):
                    return f.get(key, default)
                return getattr(f, key, default)
            except Exception:
                return default
        # Dynamic success threshold (bootstrapping)
        try:
            default_tau = 0.7
            boot_tau = float(os.getenv("CAL_BOOTSTRAP_CONF", "0.6"))
            boot_runs = int(os.getenv("CAL_BOOTSTRAP_RUNS", "0"))
            mem = self._memory()
            runs_left = mem.procedural.get("cal/bootstrap_runs_left", None)
            if runs_left is None:
                runs_left = boot_runs
                mem.procedural.set("cal/bootstrap_runs_left", runs_left)
            runs_left = int(runs_left or 0)
            tau = boot_tau if runs_left > 0 else default_tau
        except Exception:
            tau = 0.7

        for finding in findings:
            conf = _get(finding, 'confidence', 0.0) or 0.0
            cits = _get(finding, 'citations', []) or []
            if (isinstance(conf, (int, float)) and conf > tau and isinstance(cits, list) and len(cits) > 0):
                
                pattern = {
                    "type": "high_confidence_with_citations",
                    "confidence": conf,
                    "citation_count": len(cits),
                    "hierarchy": _get(finding, 'hierarchy'),
                    "remedy": _get(finding, 'remedy'),
                    "context_elements": self._extract_context_elements(context)
                }
                success_patterns.append(pattern)
        
        return success_patterns
    
    def _identify_failure_modes(self, findings: List[Finding], context: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Identify common failure modes in findings."""
        failure_modes = []
        
        def _get(f, key, default=None):
            try:
                if isinstance(f, dict):
                    return f.get(key, default)
                return getattr(f, key, default)
            except Exception:
                return default
        for finding in findings:
            failure_reasons = []
            
            # Check for missing citations
            cits = _get(finding, 'citations', []) or []
            if not isinstance(cits, list) or len(cits) == 0:
                failure_reasons.append("missing_citations")
            
            # Check for low confidence
            conf = _get(finding, 'confidence', 0.0) or 0.0
            if isinstance(conf, (int, float)) and conf < 0.5:
                failure_reasons.append("low_confidence")
            
            # Check for missing legal elements
            if not _get(finding, 'hierarchy'):
                failure_reasons.append("missing_hierarchy")
            
            if not _get(finding, 'remedy'):
                failure_reasons.append("missing_remedy")
            
            if failure_reasons:
                failure_mode = {
                    "finding_id": _get(finding, 'id', 'unknown'),
                    "failure_reasons": failure_reasons,
                    "context_elements": self._extract_context_elements(context)
                }
                failure_modes.append(failure_mode)
        
        return failure_modes
    
    def _extract_context_elements(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Extract relevant elements from context for pattern analysis."""
        context_elements = {}
        
        # Extract query type
        if 'query' in context:
            query = context['query']
            if any(keyword in query.lower() for keyword in ['art.', '§', 'abs.']):
                context_elements['query_type'] = 'legal_citation'
            elif any(keyword in query.lower() for keyword in ['eu', 'european', 'richtlinie']):
                context_elements['query_type'] = 'eu_law'
            elif any(keyword in query.lower() for keyword in ['grundgesetz', 'verfassung']):
                context_elements['query_type'] = 'constitutional'
            else:
                context_elements['query_type'] = 'general'
        
        # Extract collections used
        if 'collections' in context:
            context_elements['collections'] = context['collections']
        
        # Extract retrieval strategy
        if 'retrieval_strategy' in context:
            context_elements['retrieval_strategy'] = context['retrieval_strategy']
        
        return context_elements
    
    def _calculate_performance_score(self, quality_metrics: Dict[str, Any], 
                                   success_patterns: List[Dict[str, Any]], 
                                   failure_modes: List[Dict[str, Any]]) -> float:
        """Calculate overall performance score for an agent."""
        if not quality_metrics:
            return 0.0
        
        # Weighted scoring based on quality metrics
        weights = {
            'avg_confidence': 0.3,
            'citation_coverage': 0.25,
            'legal_consistency': 0.2,
            'remedy_appropriateness': 0.15,
            'pattern_success': 0.1
        }
        
        score = 0.0
        
        # Add weighted quality metrics
        score += quality_metrics.get('avg_confidence', 0.0) * weights['avg_confidence']
        score += quality_metrics.get('citation_coverage', 0.0) * weights['citation_coverage']
        score += quality_metrics.get('legal_consistency', 0.0) * weights['legal_consistency']
        score += quality_metrics.get('remedy_appropriateness', 0.0) * weights['remedy_appropriateness']
        
        # Add pattern success bonus
        if success_patterns:
            pattern_success_rate = min(len(success_patterns) / max(quality_metrics.get('total_findings', 1), 1), 1.0)
            score += pattern_success_rate * weights['pattern_success']
        
        # Penalize failure modes
        if failure_modes:
            failure_penalty = min(len(failure_modes) * 0.05, 0.2)  # Max 20% penalty
            score = max(0.0, score - failure_penalty)
        
        return min(1.0, max(0.0, score))
    
    def _store_agent_performance(self, agent_name: str, performance_score: float,
                                quality_metrics: Dict[str, Any], success_patterns: List[Dict[str, Any]],
                                failure_modes: List[Dict[str, Any]]):
        """Store agent performance data in learning memory."""
        timestamp = datetime.now()
        
        # Store performance score
        self.learning_memory["agent_performance"][agent_name].append({
            "score": performance_score,
            "timestamp": timestamp,
            "quality_metrics": quality_metrics
        })
        
        # Store successful strategies
        for pattern in success_patterns:
            strategy_key = f"{agent_name}_{pattern['type']}"
            if strategy_key not in self.learning_memory["successful_strategies"]:
                self.learning_memory["successful_strategies"][strategy_key] = []
            
            self.learning_memory["successful_strategies"][strategy_key].append({
                "pattern": pattern,
                "timestamp": timestamp,
                "performance_score": performance_score
            })
        
        # Store failure patterns
        for failure in failure_modes:
            failure_key = f"{agent_name}_{'_'.join(failure['failure_reasons'])}"
            if failure_key not in self.learning_memory["failure_patterns"]:
                self.learning_memory["failure_patterns"][failure_key] = []
            
            self.learning_memory["failure_patterns"][failure_key].append({
                "failure": failure,
                "timestamp": timestamp,
                "performance_score": performance_score
            })
        
        # Limit memory size
        self._limit_memory_size()
    
    def _limit_memory_size(self):
        """Limit the size of learning memory to prevent memory bloat."""
        max_entries = int(LEARNING_MEMORY_SIZE)
        
        for key in ["agent_performance", "successful_strategies", "failure_patterns"]:
            if key in self.learning_memory:
                for subkey in self.learning_memory[key]:
                    if len(self.learning_memory[key][subkey]) > max_entries:
                        # Keep only the most recent entries
                        self.learning_memory[key][subkey] = self.learning_memory[key][subkey][-max_entries:]
    
    def detect_system_patterns(self) -> Dict[str, Any]:
        """Detect system-wide patterns and insights."""
        if not self.learning_memory["agent_performance"]:
            # Provide specific insufficiency reasons for audit/debugging
            return {
                "status": "insufficient_data",
                "reasons": [
                    "no_agent_performance_records",
                    "insufficient_authoritative_web_hits",
                    "no_validated_findings_or_empty",
                ],
                "hints": [
                    "ensure web_research_results/TAS>0 before learner",
                    "increase authoritative web hits (eur-lex/curia/bverfg/juris)",
                    "populate validated_findings via gates before CAL",
                ],
            }
        
        patterns = {
            "top_performing_agents": [],
            "common_success_strategies": [],
            "systematic_failure_modes": [],
            "collaboration_opportunities": [],
            "performance_trends": {}
        }
        
        # Identify top performing agents
        agent_scores = {}
        for agent_name, performances in self.learning_memory["agent_performance"].items():
            if performances:
                recent_scores = [p["score"] for p in performances[-5:]]  # Last 5 performances
                avg_score = sum(recent_scores) / len(recent_scores)
                agent_scores[agent_name] = avg_score
        
        top_agents = sorted(agent_scores.items(), key=lambda x: x[1], reverse=True)[:3]
        patterns["top_performing_agents"] = [{"agent": agent, "score": score} for agent, score in top_agents]
        
        # Identify common success strategies
        strategy_success = defaultdict(list)
        for strategy_key, strategies in self.learning_memory["successful_strategies"].items():
            for strategy in strategies:
                strategy_success[strategy_key].append(strategy["performance_score"])
        
        common_strategies = []
        for strategy, scores in strategy_success.items():
            if len(scores) >= int(PATTERN_DETECTION_THRESHOLD):
                avg_score = sum(scores) / len(scores)
                common_strategies.append({"strategy": strategy, "avg_score": avg_score, "usage_count": len(scores)})
        
        patterns["common_success_strategies"] = sorted(common_strategies, key=lambda x: x[1], reverse=True)
        
        # Identify systematic failure modes
        failure_frequency = Counter()
        for failure_key, failures in self.learning_memory["failure_patterns"].items():
            failure_frequency[failure_key] = len(failures)
        
        systematic_failures = [{"failure": failure, "frequency": freq} 
                             for failure, freq in failure_frequency.most_common(5)]
        patterns["systematic_failure_modes"] = systematic_failures
        
        # Analyze performance trends
        for agent_name, performances in self.learning_memory["agent_performance"].items():
            if len(performances) >= 3:
                recent_scores = [p["score"] for p in performances[-3:]]
                older_scores = [p["score"] for p in performances[-6:-3]] if len(performances) >= 6 else []
                
                if older_scores:
                    recent_avg = sum(recent_scores) / len(recent_scores)
                    older_avg = sum(older_scores) / len(older_scores)
                    trend = "improving" if recent_avg > older_avg else "declining" if recent_avg < older_avg else "stable"
                    
                    patterns["performance_trends"][agent_name] = {
                        "trend": trend,
                        "recent_avg": recent_avg,
                        "older_avg": older_avg,
                        "change": recent_avg - older_avg
                    }
        
        logger.log_agent_progress(self.agent_name, "pattern_detection_complete", {
            "patterns_found": len(patterns["common_success_strategies"]),
            "failures_identified": len(patterns["systematic_failure_modes"]),
            "agents_analyzed": len(patterns["performance_trends"])
        })
        
        return patterns

    def build_router_guidance(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """LCEL-Enhanced router guidance with intelligent decision making."""
        try:
            # Inject memory priors (retrieval_prior) before chain execution
            try:
                priors = self._load_semantic_priors_for_context(context)
                if isinstance(priors, dict) and priors:
                    context = dict(context or {})
                    context["memory_priors"] = priors
            except Exception:
                pass
            guidance_chain = self.create_router_guidance_lcel_chain()
            guidance = guidance_chain.invoke(context)
            # 🆕 LLM micro-suggestions only when CRR/HMQ weak
            try:
                metrics = context.get("rfi_metrics", {}) if isinstance(context, dict) else {}
                crr_weak = float(metrics.get("CRR", 1.0) or 1.0) < 0.5
                hmq_weak = float(metrics.get("HMQ", 1.0) or 1.0) < 0.5
                if crr_weak or hmq_weak:
                    from mas_legislative.utils.llm_helpers import query_enrich_llm as _qe
                    topic = str(context.get("topic", ""))
                    law_hint = str(context.get("law_hint", ""))
                    hints = _qe(topic or "RFI gaps", law_hint=law_hint, context=str(context)[:400]) or []
                    if hints:
                        if isinstance(guidance, dict):
                            guidance.setdefault("suggestions", hints)
            except Exception:
                pass
            # Persist router guidance for future runs (semantic memory)
            try:
                mem = self._memory()
                actions = (guidance or {}).get("actions", {}) if isinstance(guidance, dict) else {}
                reasons = (guidance or {}).get("reasons", []) if isinstance(guidance, dict) else []
                if actions or reasons:
                    key = "router_guidance"
                    value = {
                        "actions": actions,
                        "reasons": reasons,
                        "context": {
                            "query_type": (context or {}).get("query_type"),
                            "collections": (context or {}).get("collections"),
                            "retrieval_strategy": (context or {}).get("retrieval_strategy"),
                        },
                    }
                    mem.semantic.upsert(
                        mtype="router_action",
                        key=key,
                        value=value,
                        tags=["router", "guidance"],
                        agent=self.agent_name,
                        score_hint=float((guidance or {}).get("score", 0.0) if isinstance(guidance, dict) else 0.0),
                        extra={"source": "cal"},
                    )
            except Exception:
                pass
            return guidance
        except Exception:
            # Fallback to original implementation
            return self._build_router_guidance_fallback(context)

    # -------------------------------
    # LLM-enhanced learning utilities
    # -------------------------------
    def _llm(self):
        if int(ENABLE_CAL_LLM) != 1:
            return None
        try:
            from langchain_openai import ChatOpenAI
            temp = 1 if str(CAL_LLM_MODEL).lower().startswith(("o", "gpt-5")) else CAL_LLM_TEMPERATURE
            return ChatOpenAI(model=CAL_LLM_MODEL, temperature=temp, openai_api_key=OPENAI_API_KEY)
        except Exception:
            return None

    def synthesize_patterns_llm(self, findings: List[Finding], topic: str) -> List[Dict[str, Any]]:
        """Optional LLM pass: cluster+name success/failure patterns and emit pattern cards."""
        if int(ENABLE_CAL_LLM) != 1:
            return []
        llm = self._llm()
        if llm is None:
            return []
        try:
            from langchain.prompts import ChatPromptTemplate
            # Escape JSON braces to avoid ChatPromptTemplate treating them as variables
            prompt = ChatPromptTemplate.from_messages([
                ("system", "Du bist ein juristischer Muster-Analyst. Antworte ausschließlich als JSON: {{\"patterns\": [ {{\"name\": str, \"type\": \"success|failure\", \"rationale\": str, \"topic\": str }} ] }}."),
                ("human", "TOPIC: {topic}\nFINDINGS (kompakt):\n{findings}\nBitte clustere semantisch, benenne prägnant, gib kurze Begründungen.")
            ])
            compact = []
            for f in findings or []:
                d = f.dict() if hasattr(f, 'dict') else f
                compact.append({
                    "issue": str(d.get("issue", ""))[:160],
                    "confidence": float(d.get("confidence", 0.0) or 0.0),
                    "citations": (d.get("citations") or [])[:2],
                    "checks": {
                        "has_pinpoint": bool((d.get("citations") or [])),
                        "has_canonical": bool((d.get("canonical_sources") or (d.get("details", {}) or {}).get("canonical_sources"))),
                    }
                })
            raw = (prompt | llm | (lambda x: x.content)).invoke({"topic": topic, "findings": json.dumps(compact, ensure_ascii=False)})
            data = json.loads(raw)
            patterns = data.get("patterns", []) if isinstance(data, dict) else []
            # persist pattern cards
            try:
                mem = self._memory()
                for p in patterns:
                    mem.semantic.upsert(
                        mtype="pattern_card",
                        key=f"{topic}:{p.get('name','pattern')}",
                        value=p,
                        tags=[str(p.get("type","pattern")), topic],
                        agent=self.agent_name,
                    )
            except Exception:
                pass
            return patterns
        except Exception as e:
            try:
                logger.log_error("CAL", e, {"action": "synthesize_patterns_llm_failed", "severity": "high", "prompt_sample": "patterns_json_skeleton"})
            except Exception:
                pass
            return []

    def plan_root_cause_router_llm(self, checks: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Optional LLM pass: map failed checks to concrete router actions and repair hints."""
        if int(ENABLE_CAL_LLM) != 1:
            return {}
        llm = self._llm()
        if llm is None:
            return {}
        try:
            from langchain.prompts import ChatPromptTemplate
            prompt = ChatPromptTemplate.from_messages([
                ("system", "Du bist ein Router-Planer. JSON-Output strikt: {{\"router\": {{\"collections\": [str], \"weights\": {{str: float}}, \"top_k\": int, \"reranker_on\": bool, \"preferred_domains\": [str], \"seed_queries\": [str]}}, \"repairs\": [str] }}."),
                ("human", "CHECKS: {checks}\nCONTEXT: {ctx}\nLeite präzise, minimalinvasive Router-Aktionen und Reparaturhinweise ab.")
            ])
            raw = (prompt | llm | (lambda x: x.content)).invoke({"checks": json.dumps(checks, ensure_ascii=False), "ctx": json.dumps(context, ensure_ascii=False)})
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except Exception as e:
            try:
                logger.log_error("CAL", e, {"action": "plan_root_cause_router_llm_failed", "severity": "high", "prompt_sample": "router_json_skeleton"})
            except Exception:
                pass
            return {}

    def create_reflective_diagnostic(self, topic: str, checks: Dict[str, Any], router: Dict[str, Any], *, diagnosis_confidence: float = 0.7) -> None:
        """Persist a compact reflective diagnostic into semantic memory."""
        try:
            mem = self._memory()
            failures = [k for k, v in (checks or {}).items() if str(k).startswith("has_") and v is False]
            value = {
                "topic": topic,
                "failure_signals": failures[:6],
                "recommended_actions": {
                    "router": {
                        "collections": router.get("collections"),
                        "weights": router.get("weights"),
                        "top_k": router.get("top_k"),
                        "reranker_on": router.get("reranker_on"),
                        "preferred_domains": router.get("preferred_domains"),
                        "seed_queries": router.get("seed_queries")
                    },
                    "edits": ["Promote citations_structured.pinpoint_text", "Quote-Window um Anchor extrahieren"]
                },
                "diagnosis_confidence": float(diagnosis_confidence),
                "source": "eval+gpt-5"
            }
            mem.semantic.upsert(
                mtype="reflective_diagnostic",
                key=f"{topic}:{'_'.join(failures) or 'general'}",
                value=value,
                tags=["diagnostic", topic],
                agent=self.agent_name,
                score_hint=float(diagnosis_confidence),
            )
        except Exception:
            pass
    
    def create_router_guidance_lcel_chain(self):
        """Create LCEL chain for intelligent router guidance generation."""
        return (
            # Phase 1: Metrics Analysis and Context Assessment
            RunnablePassthrough.assign(
                rfi_analysis=lambda x: self._analyze_rfi_components(x.get("metrics_current", {})),
                agent_performance=lambda x: self._analyze_agent_performance_history(),
                complexity_assessment=lambda x: self._assess_system_complexity(x),
                pattern_insights=lambda x: self._extract_pattern_insights()
            )
            # Phase 2: Conditional Guidance Generation
            | RunnableBranch(
                # Critical RFI gaps - force optimization
                (lambda x: x["rfi_analysis"]["has_critical_gaps"], 
                 self._create_critical_rfi_guidance_chain()),
                # Performance issues - adjust strategy
                (lambda x: x["agent_performance"]["needs_improvement"],
                 self._create_performance_improvement_guidance_chain()),
                # Pattern-based optimization
                (lambda x: x["pattern_insights"]["optimization_available"],
                 self._create_pattern_optimization_guidance_chain()),
                # Standard guidance
                self._create_standard_guidance_chain()
            )
            # Phase 3: Action Planning and Validation
            | RunnableLambda(self._finalize_router_guidance)
        )

    # Ensure graph picks up LCEL automatically by exposing the generic hook
    def create_lcel_analysis_chain(self):
        """Generic LCEL hook delegating to the router-guidance LCEL chain."""
        return self.create_router_guidance_lcel_chain()
    
    def _analyze_rfi_components(self, metrics: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze RFI components for guidance generation."""
        pac = float(metrics.get("PAC", 0.0) or 0.0)
        hmq = float(metrics.get("HMQ", 0.0) or 0.0)
        lmr = float(metrics.get("LMR", 0.0) or 0.0)
        crr = float(metrics.get("CRR", 0.0) or 0.0)
        dea = float(metrics.get("DEA", 0.0) or 0.0)
        tas = float(metrics.get("TAS", 0.0) or 0.0)
        hy = float(metrics.get("HY", 0.0) or 0.0)
        
        critical_gaps = []
        if tas == 0.0:
            critical_gaps.append("TAS")
        if crr == 0.0:
            critical_gaps.append("CRR")
        if dea == 0.0:
            critical_gaps.append("DEA")
        if lmr == 0.0:
            critical_gaps.append("LMR")
        
        return {
            "has_critical_gaps": len(critical_gaps) > 0,
            "critical_gaps": critical_gaps,
            "component_scores": {
                "PAC": pac, "HMQ": hmq, "LMR": lmr, "CRR": crr, "DEA": dea, "TAS": tas, "HY": hy
            },
            "overall_rfi_health": sum([pac*0.25, hmq*0.20, lmr*0.15, crr*0.10, dea*0.10, tas*0.10, hy*0.10])
        }
    
    def _create_critical_rfi_guidance_chain(self):
        """Create guidance chain for critical RFI gaps."""
        return RunnableLambda(self._generate_critical_rfi_actions)
    
    def _create_performance_improvement_guidance_chain(self):
        """Create guidance chain for performance improvement."""
        return RunnableLambda(self._generate_performance_improvement_actions)
    
    def _create_pattern_optimization_guidance_chain(self):
        """Create guidance chain for pattern-based optimization."""
        return RunnableLambda(self._generate_pattern_optimization_actions)
    
    def _create_standard_guidance_chain(self):
        """Create standard guidance chain."""
        return RunnableLambda(self._generate_standard_actions)
    
    def _generate_critical_rfi_actions(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        """Generate actions for critical RFI gaps."""
        rfi_analysis = analysis.get("rfi_analysis", {})
        critical_gaps = rfi_analysis.get("critical_gaps", [])
        
        actions = {
            "increase_top_k": False,
            "require_canonical": "CRR" in critical_gaps,
            "require_dual_evidence": "DEA" in critical_gaps,
            "require_pinpoint": "LMR" in critical_gaps,
            "enable_deep_web": "TAS" in critical_gaps,
            "de_only": False,
        }
        
        reasons = [f"{gap.lower()}_critical" for gap in critical_gaps]
        
        return {
            "status": "insufficient_data",
            "reasons": reasons,
            "actions": actions,
            "priority": "critical",
            "guidance_type": "rfi_optimization"
        }
    
    def _build_router_guidance_fallback(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Fallback router guidance implementation."""
        reasons: List[str] = []
        actions: Dict[str, Any] = {
            "increase_top_k": False,
            "require_canonical": False,
            "require_dual_evidence": False,
            "require_pinpoint": False,
            "enable_deep_web": False,
            "de_only": False,
        }
        try:
            metrics = (context or {}).get("metrics_current", {}) or {}
            pac = float(metrics.get("PAC", 0.0) or 0.0)
            hmq = float(metrics.get("HMQ", 0.0) or 0.0)
            lmr = float(metrics.get("LMR", 0.0) or 0.0)
            crr = float(metrics.get("CRR", 0.0) or 0.0)
            dea = float(metrics.get("DEA", 0.0) or 0.0)
            tas = float(metrics.get("TAS", 0.0) or 0.0)
            # Insufficiency reasons
            if tas == 0.0:
                reasons.append("tas_zero"); actions["enable_deep_web"] = True
            if crr == 0.0:
                reasons.append("crr_zero"); actions["require_canonical"] = True
            if dea == 0.0:
                reasons.append("dea_zero"); actions["require_dual_evidence"] = True
            if lmr == 0.0:
                reasons.append("lmr_zero"); actions["require_pinpoint"] = True
            if pac < 0.2:
                reasons.append("pac_low"); actions["increase_top_k"] = True
            if hmq < 0.3:
                reasons.append("hmq_low"); actions["increase_top_k"] = True
            status = "ok" if not reasons else "insufficient_data"
            return {"status": status, "reasons": reasons, "actions": actions}
        except Exception:
            return {"status": "ok", "reasons": [], "actions": actions}
    
    def share_strategies(self, target_agent: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Share relevant strategies with a target agent based on context.
        
        Args:
            target_agent: Name of the agent to receive strategies
            context: Context information for strategy selection
            
        Returns:
            Dict containing shared strategies and recommendations
        """
        if not int(STRATEGY_SHARING_ENABLED) == 1:
            return {"status": "strategy_sharing_disabled"}
        
        # Find relevant strategies for the target agent (in-memory)
        relevant_strategies = []
        
        for strategy_key, strategies in self.learning_memory["successful_strategies"].items():
            if target_agent in strategy_key:
                # Filter strategies by context relevance
                for strategy in strategies:
                    if self._is_strategy_relevant(strategy, context):
                        relevant_strategies.append(strategy)
        
        # Augment with memory-backed strategies from semantic/episodic
        memory_recos = []
        try:
            memory_recos = self._recommend_from_memory(target_agent, context)
        except Exception:
            memory_recos = []

        # Sort by performance score
        relevant_strategies.sort(key=lambda x: x.get("performance_score", 0.0), reverse=True)
        
        # Prepare strategy recommendations
        recommendations = []
        for strategy in relevant_strategies[:3]:  # Top 3 in-memory
            recommendation = {
                "strategy_type": strategy["pattern"]["type"],
                "performance_score": strategy.get("pattern", {}).get("performance_score", strategy.get("performance_score", 0.0)),
                "context_elements": strategy["pattern"]["context_elements"],
                "implementation_hints": self._generate_implementation_hints(strategy)
            }
            recommendations.append(recommendation)

        # Add memory-driven recommendations (already normalized to same shape)
        recommendations.extend(memory_recos[:3])
        
        # Track strategy sharing
        self.performance_metrics["strategies_shared"] += len(recommendations)
        
        logger.log_agent_progress(self.agent_name, "strategies_shared", {
            "target_agent": target_agent,
            "strategies_count": len(recommendations),
            "total_shared": self.performance_metrics["strategies_shared"]
        })
        
        return {
            "target_agent": target_agent,
            "strategies_shared": len(recommendations),
            "recommendations": recommendations,
            "timestamp": datetime.now().isoformat()
        }

    # -------------------------
    # Memory integration utils
    # -------------------------
    def _memory(self):
        if self._mem is None:
            self._mem = get_memory()
        return self._mem

    def _infer_query_type(self, context: Dict[str, Any]) -> str:
        q = (context or {}).get("query") or ""
        ql = str(q).lower()
        if any(k in ql for k in ["art.", "§", "abs."]):
            return "legal_citation"
        if any(k in ql for k in ["eu", "richtlinie", "verordnung", "tfeu", "aeuv"]):
            return "constitutional_eu"
        if any(k in ql for k in ["grundgesetz", "verfassung", "gg"]):
            return "constitutional"
        return "general"

    def _persist_learning_to_memory(self, agent_name: str, findings: List[Finding], analysis: Dict[str, Any]) -> None:
        mem = self._memory()
        quality = analysis.get("quality_metrics", {}) or {}
        perf = float(analysis.get("performance_score", 0.0) or 0.0)
        ctx = analysis.get("context", {}) or {}
        qtype = self._infer_query_type(ctx)

        # 1) Write retrieval priors (from context) to semantic memory
        try:
            priors: Dict[str, Any] = {}
            cols = ctx.get("collections") or []
            if isinstance(cols, list) and cols:
                wts = {c: 1.0/len(cols) for c in cols}
                priors = {"collection_weights": wts, "rerank_passes": 1}
            if priors:
                mem.semantic.upsert(
                    mtype="retrieval_prior",
                    key=qtype,
                    value={"weights": priors.get("collection_weights"), "rerank_passes": priors.get("rerank_passes", 1)},
                    tags=["prior", "router"],
                    agent=self.agent_name,
                    score_hint=perf,
                    extra={"quality": quality},
                )
                try:
                    logger.log_agent_progress("MEMORY", "persist_semantic_prior", {
                        "agent": agent_name,
                        "qtype": qtype,
                        "weights": list((priors.get("collection_weights") or {}).keys())
                    })
                except Exception:
                    pass
        except Exception:
            pass

        # 2) Write success/failure patterns
        try:
            for pat in analysis.get("success_patterns", []) or []:
                key = f"{agent_name}_{pat.get('type','pattern')}"
                mem.semantic.upsert(
                    mtype="success_pattern",
                    key=key,
                    value=pat,
                    tags=["success", qtype],
                    agent=agent_name,
                    score_hint=perf,
                    extra={"quality": quality},
                )
            try:
                logger.log_agent_progress("MEMORY", "persist_success_patterns", {
                    "agent": agent_name,
                    "count": len(analysis.get("success_patterns", []) or []),
                    "qtype": qtype
                })
            except Exception:
                pass
            for fail in analysis.get("failure_modes", []) or []:
                reasons = "_".join(fail.get("failure_reasons", []) or ["unknown"]).strip("_")
                key = f"{agent_name}_{reasons or 'failure'}"
                mem.semantic.upsert(
                    mtype="failure_pattern",
                    key=key,
                    value=fail,
                    tags=["failure", qtype],
                    agent=agent_name,
                    score_hint=max(0.0, 1.0 - perf),
                    extra={"quality": quality},
                )
            try:
                logger.log_agent_progress("MEMORY", "persist_failure_patterns", {
                    "agent": agent_name,
                    "count": len(analysis.get("failure_modes", []) or []),
                    "qtype": qtype
                })
            except Exception:
                pass
        except Exception:
            pass

        # 3) Write episodic episodes for each finding
        try:
            metrics = (ctx.get("metrics_current") or {}) if isinstance(ctx, dict) else {}
            for fd in findings or []:
                d = fd.dict() if hasattr(fd, "dict") else (fd if isinstance(fd, dict) else {"issue": str(fd)})
                issue = d.get("issue", "")
                cits = d.get("citations", []) or []
                first_cit = (cits[0] if isinstance(cits, list) and cits else "")
                text = f"{issue} | {d.get('severity','info')} | {first_cit} | RFI={float(metrics.get('RFI', 0.0) or 0.0):.2f}"
                record = {"query": issue, "finding": d, "meta": {"agent": agent_name, "qtype": qtype}}
                mem.save_episode_from_record(record, metrics or {})
            try:
                logger.log_agent_progress("MEMORY", "persist_episodic", {
                    "agent": agent_name,
                    "episodes": len(findings or []),
                    "qtype": qtype
                })
            except Exception:
                pass
        except Exception:
            pass

        # Extract lightweight topic tokens/domains/prompts from context to store as priors when performance was good
        try:
            if perf >= 0.6:
                topic = qtype
                # tokens from citations/anchors if present
                toks: List[str] = []
                try:
                    for f in findings or []:
                        d = f.dict() if hasattr(f, "dict") else (f if isinstance(f, dict) else {})
                        toks.extend([str(c) for c in (d.get("citations") or []) if c])
                        det = d.get("details", {}) or {}
                        if isinstance(det.get("anchors"), list):
                            toks.extend([str(a) for a in det.get("anchors") if a])
                except Exception:
                    pass
                toks = list(dict.fromkeys([t for t in toks if t]))[:12]
                self.record_success_tokens(topic, toks, agent=agent_name)
                # domains from canonical_sources
                doms: List[str] = []
                try:
                    for f in findings or []:
                        d = f.dict() if hasattr(f, "dict") else (f if isinstance(f, dict) else {})
                        cs = d.get("canonical_sources") or (d.get("details", {}) or {}).get("canonical_sources") or []
                        for row in cs or []:
                            u = str((row or {}).get("canonical_uri", ""))
                            if u:
                                from mas_legislative.tools.link_resolver import _domain as _dom
                                doms.append(_dom(u))
                except Exception:
                    pass
                doms = [d for d in dict.fromkeys([d for d in doms if d])]
                self.record_success_domains(topic, doms, agent=agent_name)
                # prompts: custom prompt or query preview
                pr: List[str] = []
                q = str(ctx.get("query") or "")
                if q:
                    pr.append(q[:200])
                if isinstance(ctx.get("custom_prompt"), str) and ctx.get("custom_prompt"):
                    pr.append(str(ctx.get("custom_prompt"))[:200])
                self.record_success_prompts(topic, list(dict.fromkeys(pr)), agent=agent_name)
        except Exception:
            pass

    def _load_semantic_priors_for_context(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Read retrieval_priors from semantic memory for the given context/query type."""
        qtype = self._infer_query_type(context)
        try:
            res = self._memory().semantic.search(qtype, limit=4, mtype="retrieval_prior")
            priors: Dict[str, Any] = {}
            for row in res or []:
                p = row.get("payload", {}) or {}
                w = p.get("value", {}).get("weights") or p.get("weights") or {}
                for k, v in (w.items() if isinstance(w, dict) else []):
                    priors[k] = max(priors.get(k, 0.0), float(v))
            # normalize
            s = sum(priors.values()) or 0.0
            if s > 0:
                priors = {k: v/s for k, v in priors.items()}
            return {"collection_weights": priors}
        except Exception:
            return {}

    def _recommend_from_memory(self, target_agent: str, context: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Suggest strategies from semantic/episodic memory for the target agent."""
        recos: List[Dict[str, Any]] = []
        q = str((context or {}).get("query") or "")
        # 1) Semantic success patterns
        try:
            rows = self._memory().semantic.search(target_agent, limit=6, mtype="success_pattern")
            for r in rows or []:
                pat = r.get("payload", {}).get("value") or r.get("payload", {})
                if isinstance(pat, dict):
                    recos.append({
                        "strategy_type": pat.get("type", "success_pattern"),
                        "performance_score": float(r.get("score", 0.0) or 0.0),
                        "context_elements": pat.get("context_elements", {}),
                        "implementation_hints": self._generate_implementation_hints({"pattern": pat}),
                    })
        except Exception:
            pass
        # 2) Episodic nearest episodes to current query
        try:
            if q:
                rows = self._memory().episodic.search(q, limit=4)
                for r in rows or []:
                    payload = r.get("payload", {}) or {}
                    recos.append({
                        "strategy_type": "episodic_prior",
                        "performance_score": float(r.get("score", 0.0) or 0.0),
                        "context_elements": payload.get("record_meta", {}),
                        "implementation_hints": ["Reuse canonical sources and evidence combination from nearest episodes"],
                    })
        except Exception:
            pass
        return recos
    
    def _is_strategy_relevant(self, strategy: Dict[str, Any], context: Dict[str, Any]) -> bool:
        """Check if a strategy is relevant to the given context."""
        strategy_context = strategy["pattern"].get("context_elements", {})
        
        # Check query type match
        if (strategy_context.get("query_type") and 
            context.get("query_type") == strategy_context["query_type"]):
            return True
        
        # Check collection match
        if (strategy_context.get("collections") and 
            context.get("collections") and 
            any(c in context["collections"] for c in strategy_context["collections"])):
            return True
        
        # Check retrieval strategy match
        if (strategy_context.get("retrieval_strategy") and 
            context.get("retrieval_strategy") == strategy_context["retrieval_strategy"]):
            return True
        
        return False
    
    def _generate_implementation_hints(self, strategy: Dict[str, Any]) -> List[str]:
        """Generate implementation hints for a strategy."""
        hints = []
        pattern = strategy["pattern"]
        
        if pattern["type"] == "high_confidence_with_citations":
            hints.append("Ensure all findings have multiple citations with precise pinpointing")
            hints.append("Maintain confidence scores above 0.7 for high-quality findings")
            hints.append("Use hierarchical classification for legal consistency")
        
        # Add more specific hints based on pattern type
        if pattern.get("hierarchy"):
            hints.append(f"Apply hierarchy classification: {pattern['hierarchy']}")
        
        if pattern.get("remedy"):
            hints.append(f"Use appropriate remedy: {pattern['remedy']}")
        
        return hints
    
    def synthesize_knowledge(self, agent_findings: Dict[str, List[Finding]], 
                           context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Synthesize knowledge from multiple agents to create comprehensive insights.
        
        Args:
            agent_findings: Dict mapping agent names to their findings
            context: Context information about the analysis
            
        Returns:
            Dict containing synthesized knowledge and insights
        """
        if not agent_findings:
            return {"status": "no_findings_to_synthesize"}
        
        synthesis = {
            "comprehensive_analysis": {},
            "conflicting_findings": [],
            "complementary_insights": [],
            "consensus_areas": [],
            "recommendations": []
        }
        
        # Analyze findings across agents
        all_findings = []
        agent_contributions = {}
        
        for agent_name, findings in agent_findings.items():
            all_findings.extend(findings)
            agent_contributions[agent_name] = len(findings)
        
        # Identify consensus areas
        consensus_findings = self._identify_consensus_findings(all_findings)
        synthesis["consensus_areas"] = consensus_findings
        
        # Identify conflicting findings
        conflicts = self._identify_conflicts(all_findings)
        synthesis["conflicting_findings"] = conflicts
        
        # Generate complementary insights
        complementary = self._generate_complementary_insights(agent_findings, context)
        synthesis["complementary_insights"] = complementary
        
        # Create comprehensive analysis
        synthesis["comprehensive_analysis"] = {
            "total_findings": len(all_findings),
            "agent_contributions": agent_contributions,
            "consensus_count": len(consensus_findings),
            "conflict_count": len(conflicts),
            "complementary_count": len(complementary)
        }
        
        # Generate recommendations
        synthesis["recommendations"] = self._generate_synthesis_recommendations(
            consensus_findings, conflicts, complementary, context
        )
        
        # Store synthesis in memory
        synthesis_key = f"synthesis_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        self.learning_memory["knowledge_synthesis"][synthesis_key] = synthesis
        
        logger.log_agent_progress(self.agent_name, "knowledge_synthesis_complete", {
            "findings_synthesized": len(all_findings),
            "agents_involved": len(agent_findings),
            "consensus_found": len(consensus_findings),
            "conflicts_resolved": len(conflicts)
        })
        
        return synthesis
    
    def _identify_consensus_findings(self, findings: List[Finding]) -> List[Dict[str, Any]]:
        """Identify findings that show consensus across different aspects."""
        consensus_findings = []
        
        # Helper to access fields on dicts or pydantic objects
        def _get(f, key, default=None):
            try:
                if isinstance(f, dict):
                    return f.get(key, default)
                return getattr(f, key, default)
            except Exception:
                return default

        # Group findings by similar issues
        issue_groups = defaultdict(list)
        for finding in findings:
            issue_val = _get(finding, 'issue')
            if issue_val:
                issue_key = str(issue_val).lower().strip()
                issue_groups[issue_key].append(finding)
        
        # Check for consensus in each group
        for issue, group_findings in issue_groups.items():
            if len(group_findings) >= 2:  # At least 2 findings for consensus
                # Check if findings agree on key aspects
                hierarchies = [
                    _get(f, 'hierarchy') for f in group_findings if _get(f, 'hierarchy')
                ]
                remedies = [
                    _get(f, 'remedy') for f in group_findings if _get(f, 'remedy')
                ]
                
                if hierarchies and len(set(hierarchies)) == 1:  # Same hierarchy
                    consensus_findings.append({
                        "issue": issue,
                        "consensus_type": "hierarchy_agreement",
                        "agreed_value": hierarchies[0],
                        "supporting_findings": len(group_findings),
                        "confidence_range": [
                            _get(f, 'confidence') for f in group_findings if isinstance(_get(f, 'confidence'), (int, float))
                        ]
                    })
                
                if remedies and len(set(remedies)) == 1:  # Same remedy
                    consensus_findings.append({
                        "issue": issue,
                        "consensus_type": "remedy_agreement",
                        "agreed_value": remedies[0],
                        "supporting_findings": len(group_findings),
                        "confidence_range": [
                            _get(f, 'confidence') for f in group_findings if isinstance(_get(f, 'confidence'), (int, float))
                        ]
                    })
        
        return consensus_findings
    
    def _identify_conflicts(self, findings: List[Finding]) -> List[Dict[str, Any]]:
        """Identify conflicting findings that need resolution."""
        conflicts = []
        
        # Helper to access fields on dicts or pydantic objects
        def _get(f, key, default=None):
            try:
                if isinstance(f, dict):
                    return f.get(key, default)
                return getattr(f, key, default)
            except Exception:
                return default

        # Group findings by similar issues
        issue_groups = defaultdict(list)
        for finding in findings:
            issue_val = _get(finding, 'issue')
            if issue_val:
                issue_key = str(issue_val).lower().strip()
                issue_groups[issue_key].append(finding)
        
        # Check for conflicts in each group
        for issue, group_findings in issue_groups.items():
            if len(group_findings) >= 2:
                # Check for conflicting hierarchies
                hierarchies = [
                    _get(f, 'hierarchy') for f in group_findings if _get(f, 'hierarchy')
                ]
                if hierarchies and len(set(hierarchies)) > 1:
                    conflicts.append({
                        "issue": issue,
                        "conflict_type": "hierarchy_conflict",
                        "conflicting_values": list(set(hierarchies)),
                        "involved_findings": len(group_findings),
                        "severity": "high" if "gg_supremacy" in hierarchies else "medium"
                    })
                
                # Check for conflicting remedies
                remedies = [
                    _get(f, 'remedy') for f in group_findings if _get(f, 'remedy')
                ]
                if remedies and len(set(remedies)) > 1:
                    conflicts.append({
                        "issue": issue,
                        "conflict_type": "remedy_conflict",
                        "conflicting_values": list(set(remedies)),
                        "involved_findings": len(group_findings),
                        "severity": "medium"
                    })
        
        return conflicts
    
    def _generate_complementary_insights(self, agent_findings: Dict[str, List[Finding]], 
                                       context: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Generate complementary insights from different agent perspectives."""
        complementary_insights = []
        
        # Analyze how different agents complement each other
        agent_coverage = {}
        for agent_name, findings in agent_findings.items():
            coverage = {
                "total_findings": len(findings),
                "avg_confidence": 0.0,
                "citation_coverage": 0.0,
                "legal_elements": set()
            }
            
            if findings:
                # Helper to access fields on dicts or pydantic objects
                def _get(f, key, default=None):
                    try:
                        if isinstance(f, dict):
                            return f.get(key, default)
                        return getattr(f, key, default)
                    except Exception:
                        return default

                confidences = [
                    _get(f, 'confidence') for f in findings if isinstance(_get(f, 'confidence'), (int, float))
                ]
                coverage["avg_confidence"] = sum(confidences) / len(confidences) if confidences else 0.0
                
                findings_with_citations = [
                    f for f in findings
                    if isinstance(_get(f, 'citations', []), list) and len(_get(f, 'citations', [])) > 0
                ]
                coverage["citation_coverage"] = len(findings_with_citations) / len(findings)
                
                for finding in findings:
                    hierarchy_val = _get(finding, 'hierarchy')
                    if hierarchy_val:
                        coverage["legal_elements"].add(hierarchy_val)
                    remedy_val = _get(finding, 'remedy')
                    if remedy_val:
                        coverage["legal_elements"].add(remedy_val)
            
            agent_coverage[agent_name] = coverage
        
        # Identify complementary strengths
        for agent1, coverage1 in agent_coverage.items():
            for agent2, coverage2 in agent_coverage.items():
                if agent1 != agent2:
                    # Check if agents complement each other
                    if (coverage1["avg_confidence"] > 0.7 and coverage2["avg_confidence"] > 0.7 and
                        coverage1["citation_coverage"] > 0.8 and coverage2["citation_coverage"] > 0.8):
                        
                        complementary_insights.append({
                            "type": "high_quality_complementary",
                            "agents": [agent1, agent2],
                            "strength": "Both agents produce high-quality, well-cited findings",
                            "recommendation": "Consider joint analysis for complex legal issues"
                        })
                    
                    # Check for different legal element coverage
                    if coverage1["legal_elements"] and coverage2["legal_elements"]:
                        common_elements = coverage1["legal_elements"] & coverage2["legal_elements"]
                        unique_elements = coverage1["legal_elements"] ^ coverage2["legal_elements"]
                        
                        if unique_elements:
                            complementary_insights.append({
                                "type": "diverse_legal_coverage",
                                "agents": [agent1, agent2],
                                "strength": f"Agents cover different legal aspects: {list(unique_elements)}",
                                "recommendation": "Combine findings for comprehensive legal analysis"
                            })
        
        return complementary_insights
    
    def _generate_synthesis_recommendations(self, consensus_findings: List[Dict[str, Any]], 
                                          conflicts: List[Dict[str, Any]], 
                                          complementary_insights: List[Dict[str, Any]], 
                                          context: Dict[str, Any]) -> List[str]:
        """Generate actionable recommendations based on synthesis."""
        recommendations = []
        
        # Recommendations based on consensus
        if consensus_findings:
            recommendations.append("High confidence in consensus areas - prioritize these findings in final report")
            recommendations.append("Use consensus findings as anchor points for legal analysis")
        
        # Recommendations for conflict resolution
        if conflicts:
            recommendations.append("Resolve hierarchy conflicts by consulting constitutional law precedence")
            recommendations.append("For remedy conflicts, consider legal doctrine and practical feasibility")
            recommendations.append("Engage in cross-agent discussion to resolve conflicting interpretations")
        
        # Recommendations for complementary insights
        if complementary_insights:
            recommendations.append("Leverage complementary agent strengths for comprehensive coverage")
            recommendations.append("Consider joint agent analysis for complex legal issues")
        
        # General recommendations
        recommendations.append("Maintain consistent citation standards across all findings")
        recommendations.append("Ensure all findings have appropriate confidence scores and legal hierarchy")
        
        return recommendations
    
    def get_learning_summary(self) -> Dict[str, Any]:
        """Get a summary of the learning system's current state and performance."""
        summary = {
            "learning_enabled": bool(int(CROSS_AGENT_LEARNING_ENABLED) == 1),
            "performance_metrics": self.performance_metrics,
            "memory_usage": {
                "agent_performance_entries": sum(len(entries) for entries in self.learning_memory["agent_performance"].values()),
                "successful_strategies": sum(len(strategies) for strategies in self.learning_memory["successful_strategies"].values()),
                "failure_patterns": sum(len(failures) for failures in self.learning_memory["failure_patterns"].values()),
                "knowledge_synthesis_count": len(self.learning_memory["knowledge_synthesis"])
            },
            "recent_patterns": self.detect_system_patterns(),
            "timestamp": datetime.now().isoformat()
        }
        
        return summary
    
    def _load_learning_data(self):
        """Load existing learning data from persistent storage if available."""
        # This would typically load from a database or file
        # For now, we'll just log that the system is ready
        logger.log_agent_progress(self.agent_name, "learning_data_loaded", {
            "status": "ready",
            "memory_initialized": True
        })
    
    def save_learning_data(self):
        """Save learning data to persistent storage."""
        # This would typically save to a database or file
        # For now, we'll just log the save operation
        logger.log_agent_progress(self.agent_name, "learning_data_saved", {
            "status": "saved",
            "timestamp": datetime.now().isoformat()
        })

    def record_success_tokens(self, topic: str, tokens: List[str], *, agent: str = "") -> None:
        try:
            mem = self._memory()
            for tok in tokens or []:
                if not tok:
                    continue
                mem.semantic.upsert(
                    mtype="success_token",
                    key=str(topic or "general").lower(),
                    value=str(tok),
                    tags=["token", "prior"],
                    agent=agent or self.agent_name,
                )
        except Exception:
            pass

    def record_success_domains(self, topic: str, domains: List[str], *, agent: str = "") -> None:
        try:
            mem = self._memory()
            for dom in domains or []:
                if not dom:
                    continue
                mem.semantic.upsert(
                    mtype="success_domain",
                    key=str(topic or "general").lower(),
                    value=str(dom).lower(),
                    tags=["domain", "prior"],
                    agent=agent or self.agent_name,
                )
        except Exception:
            pass

    def record_success_prompts(self, topic: str, prompts: List[str], *, agent: str = "") -> None:
        try:
            mem = self._memory()
            for pr in prompts or []:
                if not pr:
                    continue
                mem.semantic.upsert(
                    mtype="success_prompt",
                    key=str(topic or "general").lower(),
                    value=str(pr)[:400],
                    tags=["prompt", "prior"],
                    agent=agent or self.agent_name,
                )
        except Exception:
            pass

    def suggest_hints(self, topic: str, *, limit: int = 8) -> Dict[str, Any]:
        """Return learned heuristics for a topic: tokens, domains, prompts, retrieval priors."""
        hints: Dict[str, Any] = {"tokens": [], "domains": [], "prompts": [], "retrieval_priors": {}}
        try:
            mem = self._memory()
            tkey = (topic or "general").lower()
            # tokens
            for row in mem.semantic.search(tkey, limit=limit, mtype="success_token"):
                v = (row.get("payload", {}) or {}).get("value")
                if v and v not in hints["tokens"]:
                    hints["tokens"].append(v)
            # domains
            for row in mem.semantic.search(tkey, limit=limit, mtype="success_domain"):
                v = (row.get("payload", {}) or {}).get("value")
                if v and v not in hints["domains"]:
                    hints["domains"].append(v)
            # prompts
            for row in mem.semantic.search(tkey, limit=limit, mtype="success_prompt"):
                v = (row.get("payload", {}) or {}).get("value")
                if v and v not in hints["prompts"]:
                    hints["prompts"].append(v)
            # retrieval priors (reuse existing)
            pri = self._load_semantic_priors_for_context({"query": topic}) or {}
            if pri:
                hints["retrieval_priors"].update(pri)
        except Exception:
            pass
        return hints

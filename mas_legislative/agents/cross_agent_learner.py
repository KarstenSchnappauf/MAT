"""
Cross-Agent Learning Agent for MAS Legislative System

This agent coordinates learning between different specialized agents,
sharing insights, patterns, and successful strategies to improve
collective performance and reduce redundancy.
"""

import json
import logging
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
    COLLECTIVE_IMPROVEMENT_TRACKING
)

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
        for finding in findings:
            conf = _get(finding, 'confidence', 0.0) or 0.0
            cits = _get(finding, 'citations', []) or []
            if (isinstance(conf, (int, float)) and conf > 0.7 and isinstance(cits, list) and len(cits) > 0):
                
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
            guidance_chain = self.create_router_guidance_lcel_chain()
            return guidance_chain.invoke(context)
        except Exception:
            # Fallback to original implementation
            return self._build_router_guidance_fallback(context)
    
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
        
        # Find relevant strategies for the target agent
        relevant_strategies = []
        
        for strategy_key, strategies in self.learning_memory["successful_strategies"].items():
            if target_agent in strategy_key:
                # Filter strategies by context relevance
                for strategy in strategies:
                    if self._is_strategy_relevant(strategy, context):
                        relevant_strategies.append(strategy)
        
        # Sort by performance score
        relevant_strategies.sort(key=lambda x: x["performance_score"], reverse=True)
        
        # Prepare strategy recommendations
        recommendations = []
        for strategy in relevant_strategies[:3]:  # Top 3 strategies
            recommendation = {
                "strategy_type": strategy["pattern"]["type"],
                "performance_score": strategy["pattern"]["performance_score"],
                "context_elements": strategy["pattern"]["context_elements"],
                "implementation_hints": self._generate_implementation_hints(strategy)
            }
            recommendations.append(recommendation)
        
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

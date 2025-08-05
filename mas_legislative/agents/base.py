from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field
import json

class ConfidenceMetrics(BaseModel):
    overall_confidence: float = Field(..., ge=0, le=1)
    factors: Dict[str, float] = {}
    reasoning: str = ""
    needs_additional_sources: bool = False
    recommended_actions: List[str] = []

class Finding(BaseModel):
    issue: str
    confidence: float = Field(..., ge=0, le=1)
    norm_refs: list[str] = []
    severity: str = "info"
    details: dict[str, Any] = {}
    confidence_metrics: Optional[ConfidenceMetrics] = None

class BaseAgent(ABC):
    system_prompt: str
    model_name: str
    confidence_threshold: float = 0.7  # Default confidence threshold

    @abstractmethod
    def run(self, *args, **kwargs) -> Any:
        ...

    def assess_confidence(self, finding: Finding, context: Dict[str, Any] = None) -> ConfidenceMetrics:
        """
        Assess confidence in a finding based on various factors
        
        Args:
            finding: The finding to assess
            context: Additional context (retrieved documents, etc.)
            
        Returns:
            ConfidenceMetrics with detailed confidence assessment
        """
        if context is None:
            context = {}
        
        # Base confidence factors
        factors = {
            "finding_confidence": finding.confidence,
            "context_quality": self._assess_context_quality(context),
            "norm_reference_strength": self._assess_norm_references(finding.norm_refs),
            "issue_specificity": self._assess_issue_specificity(finding.issue)
        }
        
        # Calculate weighted overall confidence
        weights = {
            "finding_confidence": 0.4,
            "context_quality": 0.3,
            "norm_reference_strength": 0.2,
            "issue_specificity": 0.1
        }
        
        overall_confidence = sum(factors[f] * weights[f] for f in factors)
        
        # Determine if additional sources are needed
        needs_additional = overall_confidence < self.confidence_threshold
        
        # Generate recommendations
        recommendations = self._generate_recommendations(factors, overall_confidence, context)
        
        return ConfidenceMetrics(
            overall_confidence=overall_confidence,
            factors=factors,
            reasoning=self._explain_confidence_reasoning(factors, overall_confidence),
            needs_additional_sources=needs_additional,
            recommended_actions=recommendations
        )

    def _assess_context_quality(self, context: Dict[str, Any]) -> float:
        """Assess quality of retrieved context"""
        if not context:
            return 0.0
        
        retrieved_docs = context.get("retrieved_documents", [])
        if not retrieved_docs:
            return 0.0
        
        # Assess based on number and quality of retrieved documents
        doc_count_score = min(len(retrieved_docs) / 5, 1.0)  # Optimal around 5 docs
        
        # Assess average relevance score
        scores = [doc.get("score", 0) for doc in retrieved_docs]
        avg_score = sum(scores) / len(scores) if scores else 0
        relevance_score = min(avg_score, 1.0)
        
        # Assess collection diversity
        collections = set(doc.get("source_collection", "") for doc in retrieved_docs)
        diversity_score = min(len(collections) / 2, 1.0)  # Good to have 2 collections
        
        return (doc_count_score + relevance_score + diversity_score) / 3

    def _assess_norm_references(self, norm_refs: List[str]) -> float:
        """Assess strength of legal norm references"""
        if not norm_refs:
            return 0.0
        
        # More specific references = higher confidence
        specificity_score = 0
        for ref in norm_refs:
            if "Art." in ref or "Article" in ref:
                specificity_score += 0.3
            if "Abs." in ref or "paragraph" in ref:
                specificity_score += 0.2
            if any(num in ref for num in "0123456789"):
                specificity_score += 0.1
        
        return min(specificity_score / len(norm_refs), 1.0)

    def _assess_issue_specificity(self, issue: str) -> float:
        """Assess how specific and detailed the issue description is"""
        if not issue or len(issue) < 20:
            return 0.0
        
        # Factors indicating specificity
        specificity_indicators = [
            len(issue) > 100,  # Detailed description
            any(keyword in issue.lower() for keyword in ["artikel", "paragraph", "absatz", "norm"]),
            any(keyword in issue.lower() for keyword in ["widerspruch", "kollision", "verfassungswidrig"]),
            issue.count(".") > 1,  # Multiple sentences
        ]
        
        return sum(specificity_indicators) / len(specificity_indicators)

    def _explain_confidence_reasoning(self, factors: Dict[str, float], overall_confidence: float) -> str:
        """Generate human-readable reasoning for confidence assessment"""
        reasoning_parts = []
        
        if factors["finding_confidence"] > 0.8:
            reasoning_parts.append("Agent zeigt hohe Sicherheit in der Analyse")
        elif factors["finding_confidence"] < 0.5:
            reasoning_parts.append("Agent zeigt Unsicherheit in der Analyse")
        
        if factors["context_quality"] > 0.7:
            reasoning_parts.append("Gute Qualität der abgerufenen Rechtsdokumente")
        elif factors["context_quality"] < 0.4:
            reasoning_parts.append("Schwache Kontextqualität aus Dokumentenabfrage")
        
        if factors["norm_reference_strength"] > 0.6:
            reasoning_parts.append("Starke Bezugnahme auf spezifische Rechtsnormen")
        elif factors["norm_reference_strength"] < 0.3:
            reasoning_parts.append("Schwache oder unspezifische Normverweise")
        
        confidence_level = "hoch" if overall_confidence > 0.8 else "mittel" if overall_confidence > 0.5 else "niedrig"
        
        base_reasoning = f"Gesamtvertrauen: {confidence_level} ({overall_confidence:.2f})"
        if reasoning_parts:
            return base_reasoning + " - " + "; ".join(reasoning_parts)
        return base_reasoning

    def _generate_recommendations(self, factors: Dict[str, float], overall_confidence: float, context: Dict[str, Any]) -> List[str]:
        """Generate actionable recommendations based on confidence assessment"""
        recommendations = []
        
        if overall_confidence < 0.5:
            recommendations.append("Zusätzliche Datenquellen konsultieren")
        
        if factors["context_quality"] < 0.4:
            recommendations.append("Erweiterte Dokumentensuche durchführen")
            recommendations.append("Alternative Suchbegriffe verwenden")
        
        if factors["norm_reference_strength"] < 0.3:
            recommendations.append("Spezifischere Rechtsgrundlagen identifizieren")
        
        # Collection-specific recommendations
        retrieved_docs = context.get("retrieved_documents", [])
        collections_used = set(doc.get("source_collection", "") for doc in retrieved_docs)
        
        if "eu_law" not in collections_used and any(keyword in context.get("query", "").lower() 
                                                  for keyword in ["eu", "european", "regulation", "directive"]):
            recommendations.append("EU-Rechtssammlung hinzuziehen")
        
        if "bundesgesetze" not in collections_used and any(keyword in context.get("query", "").lower() 
                                                         for keyword in ["grundgesetz", "gg", "bundestag"]):
            recommendations.append("Deutsche Gesetzessammlung ergänzen")
        
        return recommendations

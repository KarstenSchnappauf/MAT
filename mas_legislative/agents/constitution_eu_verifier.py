import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.base import BaseAgent, Finding, ConfidenceMetrics
from config import *
from typing import List, Dict, Any, Optional, Tuple
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json
import sys
import os

# Import dual collection search
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.retrieval import smart_collection_search, dual_collection_search, EU_LAW_COLLECTION, QDRANT_COLLECTION

class ConstitutionEUVerifier(BaseAgent):
    def __init__(self):
        self.system_prompt = (
            "Du prüfst Textabschnitte auf Verfassungs- und EU-Rechtskonformität mit intelligenter Datenquellennutzung. "
            "Analysiere zunächst den Kontext und entscheide, ob zusätzliche EU-Rechtsquellen benötigt werden. "
            "Antworte als JSON: {{'issue': str, 'confidence': 0-1, 'norm_refs': list, 'needs_eu_law': bool, 'analysis_scope': str}}"
        )
        self.model_name = AGENT_MODEL
        self.llm = ChatOpenAI(model=self.model_name, temperature=0.0, openai_api_key=OPENAI_API_KEY)
        self.primary_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt),
            ("user", "DRAFT_CHUNK:\n{chunk}\n---\nRETRIEVED_CONTEXT:\n{context}")
        ])
        
        # Enhanced prompt for comprehensive analysis
        self.comprehensive_prompt = ChatPromptTemplate.from_messages([
            ("system", (
                "Du führst eine umfassende Verfassungs- und EU-Rechtsprüfung durch. "
                "Du hast Zugriff auf deutsche Gesetze UND EU-Recht. Nutze beide Quellen optimal. "
                "Antworte als JSON: {{'issue': str, 'confidence': 0-1, 'norm_refs': list, 'severity': str, "
                "'constitutional_analysis': str, 'eu_law_analysis': str, 'final_assessment': str}}"
            )),
            ("user", "DRAFT_CHUNK:\n{chunk}\n---\nDE_CONTEXT:\n{de_context}\n---\nEU_CONTEXT:\n{eu_context}")
        ])
        
        # Collections preference based on agent role
        self.preferred_collections = [QDRANT_COLLECTION, EU_LAW_COLLECTION]
        self.confidence_threshold = 0.6  # Lower threshold for constitutional issues

    def run(self, chunk: str, context: str, collections: List[str] = None, 
            planning_context: Dict[str, Any] = None) -> Finding:
        """
        Enhanced run method with intelligent collection usage and confidence assessment
        
        Args:
            chunk: Text chunk to analyze
            context: Initial context (legacy support)
            collections: Preferred collections from planner
            planning_context: Planning context with collection weights
            
        Returns:
            Finding with confidence metrics and potential need for additional sources
        """
        # Use planned collections or defaults
        if collections is None:
            collections = self.preferred_collections
        
        # Step 1: Initial analysis with available context
        initial_finding = self._perform_initial_analysis(chunk, context)
        
        # Step 2: Assess if we need additional EU law sources
        if initial_finding.confidence_metrics and initial_finding.confidence_metrics.needs_additional_sources:
            # Perform enhanced search if confidence is low
            enhanced_finding = self._perform_enhanced_analysis(chunk, collections, planning_context)
            return enhanced_finding
        
        return initial_finding

    def run_with_collections(self, chunk: str, collections: List[str], 
                           collection_weights: Dict[str, float] = None) -> Tuple[Finding, Dict[str, Any]]:
        """
        Run analysis with specific collections and return search context
        
        Args:
            chunk: Text chunk to analyze
            collections: Collections to search
            collection_weights: Weights for different collections
            
        Returns:
            Tuple of (Finding, search_context)
        """
        # Perform smart collection search
        search_result = smart_collection_search(
            query=chunk,
            collections=collections,
            top_k=TOP_K,
            confidence_threshold=self.confidence_threshold
        )
        
        retrieved_docs = search_result["results"]
        confidence_metrics = search_result["confidence_metrics"]
        
        # Separate contexts by collection for comprehensive analysis
        de_context = "\n\n".join([
            r["content"] for r in retrieved_docs 
            if r.get("source_collection") == QDRANT_COLLECTION
        ])
        
        eu_context = "\n\n".join([
            r["content"] for r in retrieved_docs 
            if r.get("source_collection") == EU_LAW_COLLECTION
        ])
        
        # Choose analysis method based on available contexts
        if de_context and eu_context:
            finding = self._comprehensive_analysis(chunk, de_context, eu_context)
        else:
            # Fallback to single context analysis
            combined_context = "\n\n".join([r["content"] for r in retrieved_docs])
            finding = self._single_context_analysis(chunk, combined_context)
        
        # Enhance finding with confidence assessment
        finding.confidence_metrics = self.assess_confidence(finding, {
            "retrieved_documents": retrieved_docs,
            "query": chunk,
            "search_confidence": confidence_metrics,
            "collections_used": collections
        })
        
        # Determine if additional sources are needed
        if finding.confidence_metrics.needs_additional_sources:
            # Add recommendations for additional collections
            additional_collections = search_result.get("recommended_additional_collections", [])
            if additional_collections:
                finding.details["recommended_additional_collections"] = additional_collections
        
        search_context = {
            "retrieved_documents": retrieved_docs,
            "search_metrics": confidence_metrics,
            "collections_used": collections,
            "needs_additional_search": search_result["needs_additional_search"]
        }
        
        return finding, search_context

    def _perform_initial_analysis(self, chunk: str, context: str) -> Finding:
        """Perform initial analysis with legacy context"""
        chain = self.primary_prompt | self.llm | (lambda x: x.content)
        raw = chain.invoke({"chunk": chunk, "context": context})
        
        try:
            data = json.loads(raw)
            finding = Finding(
                issue=data.get("issue", ""),
                confidence=data.get("confidence", 0.5),
                norm_refs=data.get("norm_refs", []),
                severity=data.get("severity", "info"),
                details=data
            )
            
            # Quick confidence assessment
            finding.confidence_metrics = self.assess_confidence(finding, {
                "query": chunk,
                "retrieved_documents": [{"content": context, "source_collection": "unknown"}]
            })
            
            return finding
            
        except Exception as e:
            return Finding(
                issue=raw[:200] if raw else "Analysis failed",
                confidence=0.3,
                severity="error",
                details={"error": str(e), "raw_response": raw[:500] if raw else ""}
            )

    def _perform_enhanced_analysis(self, chunk: str, collections: List[str], 
                                 planning_context: Dict[str, Any] = None) -> Finding:
        """Perform enhanced analysis with multiple collections"""
        collection_weights = None
        if planning_context:
            collection_weights = planning_context.get("collection_weights")
        
        finding, search_context = self.run_with_collections(chunk, collections, collection_weights)
        
        # Add details about the enhanced search process
        finding.details.update({
            "analysis_type": "enhanced_multi_collection",
            "collections_searched": collections,
            "search_context": search_context
        })
        
        return finding

    def _comprehensive_analysis(self, chunk: str, de_context: str, eu_context: str) -> Finding:
        """Perform comprehensive analysis with both DE and EU contexts"""
        chain = self.comprehensive_prompt | self.llm | (lambda x: x.content)
        raw = chain.invoke({
            "chunk": chunk, 
            "de_context": de_context[:2000],  # Limit context size
            "eu_context": eu_context[:2000]
        })
        
        try:
            data = json.loads(raw)
            return Finding(
                issue=data.get("issue", ""),
                confidence=data.get("confidence", 0.5),
                norm_refs=data.get("norm_refs", []),
                severity=data.get("severity", "info"),
                details={
                    "constitutional_analysis": data.get("constitutional_analysis", ""),
                    "eu_law_analysis": data.get("eu_law_analysis", ""),
                    "final_assessment": data.get("final_assessment", ""),
                    "analysis_type": "comprehensive_dual_collection"
                }
            )
        except Exception as e:
            return Finding(
                issue=raw[:200] if raw else "Comprehensive analysis failed",
                confidence=0.4,
                severity="error",
                details={"error": str(e), "analysis_type": "comprehensive_dual_collection"}
            )

    def _single_context_analysis(self, chunk: str, context: str) -> Finding:
        """Fallback single context analysis"""
        return self._perform_initial_analysis(chunk, context)

    def request_additional_eu_law_context(self, chunk: str, current_confidence: float) -> Optional[str]:
        """
        Request additional EU law context when confidence is low
        Used by other agents in feedback loops
        
        Args:
            chunk: Text chunk that needs additional context
            current_confidence: Current confidence level of requesting agent
            
        Returns:
            Additional EU law context or None if not helpful
        """
        if current_confidence > 0.7:
            return None  # No additional context needed
        
        # Search specifically in EU law collection
        eu_results = dual_collection_search(
            query=chunk,
            collections=[EU_LAW_COLLECTION],
            top_k=5
        )
        
        if not eu_results:
            return None
        
        # Return consolidated EU context
        eu_context = "\n\n".join([r["content"] for r in eu_results])
        return eu_context[:1500]  # Limit context size

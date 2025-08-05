#!/usr/bin/env python3
"""
Test script for dual collection integration with feedback loops
Tests the enhanced MAS legislative system with both bundesgesetze and eu_law collections
"""

import sys
import os
import json
from typing import Dict, Any

# Add current directory to path and clean problematic paths
sys.path = [p for p in sys.path if 'deer-flow' not in p]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tools.retrieval import (
    dual_collection_search, 
    smart_collection_search, 
    get_available_collections,
    validate_collection_access,
    QDRANT_COLLECTION,
    EU_LAW_COLLECTION
)
from agents.planner_agent import PlannerAgent
from agents.constitution_eu_verifier import ConstitutionEUVerifier
from agents.collision_detector import CollisionDetector
from agents.delegation_checker import DelegationChecker
from utils.logger import logger

def print_section(title: str):
    """Print formatted section header"""
    print(f"\n{'='*60}")
    print(f"🔧 {title}")
    print(f"{'='*60}")

def print_result(test_name: str, success: bool, details: str = ""):
    """Print test result"""
    status = "✅ PASS" if success else "❌ FAIL"
    print(f"{status} {test_name}")
    if details:
        print(f"   {details}")

def test_collection_availability():
    """Test if both collections are available"""
    print_section("Collection Availability Test")
    
    try:
        available_collections = get_available_collections()
        print(f"Available collections: {available_collections}")
        
        bundesgesetze_available = QDRANT_COLLECTION in available_collections
        eu_law_available = EU_LAW_COLLECTION in available_collections
        
        print_result("Bundesgesetze collection", bundesgesetze_available)
        print_result("EU Law collection", eu_law_available)
        
        # Test validation function
        validation_result = validate_collection_access([QDRANT_COLLECTION, EU_LAW_COLLECTION])
        print(f"Validation result: {validation_result}")
        
        return bundesgesetze_available and eu_law_available
        
    except Exception as e:
        print_result("Collection availability test", False, f"Error: {e}")
        return False

def test_dual_collection_search():
    """Test dual collection search functionality"""
    print_section("Dual Collection Search Test")
    
    test_queries = [
        ("Grundgesetz Artikel 20", "Should find German constitutional law"),
        ("EU Regulation fisheries", "Should find EU fisheries regulations"),
        ("Verfassungswidrig EU Richtlinie", "Should find both German and EU sources")
    ]
    
    success_count = 0
    for query, description in test_queries:
        try:
            print(f"\n🔍 Testing query: '{query}' ({description})")
            
            # Test single collection searches
            de_results = dual_collection_search(query, [QDRANT_COLLECTION], top_k=3)
            eu_results = dual_collection_search(query, [EU_LAW_COLLECTION], top_k=3)
            
            # Test dual collection search
            dual_results = dual_collection_search(
                query, 
                [QDRANT_COLLECTION, EU_LAW_COLLECTION], 
                top_k=5
            )
            
            print(f"   German law results: {len(de_results)}")
            print(f"   EU law results: {len(eu_results)}")
            print(f"   Dual collection results: {len(dual_results)}")
            
            # Check collection diversity in dual results
            collections_found = set(r.get('source_collection') for r in dual_results)
            print(f"   Collections in dual results: {collections_found}")
            
            test_success = len(dual_results) > 0
            print_result(f"Query: {query}", test_success)
            
            if test_success:
                success_count += 1
                
        except Exception as e:
            print_result(f"Query: {query}", False, f"Error: {e}")
    
    overall_success = success_count == len(test_queries)
    print_result("Overall dual collection search", overall_success, 
                f"{success_count}/{len(test_queries)} queries successful")
    
    return overall_success

def test_smart_collection_search():
    """Test smart collection search with confidence assessment"""
    print_section("Smart Collection Search Test")
    
    test_cases = [
        {
            "query": "Artikel 20 Grundgesetz Staatsform",
            "collections": [QDRANT_COLLECTION],
            "expected_confidence": 0.6
        },
        {
            "query": "Commission Regulation EU fisheries technical measures",
            "collections": [EU_LAW_COLLECTION],
            "expected_confidence": 0.5
        },
        {
            "query": "Verfassungskonformität EU Richtlinie Implementation",
            "collections": [QDRANT_COLLECTION, EU_LAW_COLLECTION],
            "expected_confidence": 0.7
        }
    ]
    
    success_count = 0
    for i, test_case in enumerate(test_cases):
        try:
            print(f"\n🧠 Test case {i+1}: {test_case['query'][:50]}...")
            
            search_result = smart_collection_search(
                query=test_case["query"],
                collections=test_case["collections"],
                confidence_threshold=0.5
            )
            
            results = search_result["results"]
            confidence_metrics = search_result["confidence_metrics"]
            needs_additional = search_result["needs_additional_search"]
            
            print(f"   Results found: {len(results)}")
            print(f"   Overall confidence: {confidence_metrics.get('overall_confidence', 0):.3f}")
            print(f"   Needs additional search: {needs_additional}")
            print(f"   Collections used: {test_case['collections']}")
            
            # Check if we got reasonable results
            test_success = (
                len(results) > 0 and 
                confidence_metrics.get('overall_confidence', 0) > 0.1
            )
            
            print_result(f"Smart search case {i+1}", test_success)
            
            if test_success:
                success_count += 1
                
        except Exception as e:
            print_result(f"Smart search case {i+1}", False, f"Error: {e}")
    
    overall_success = success_count == len(test_cases)
    print_result("Overall smart collection search", overall_success,
                f"{success_count}/{len(test_cases)} cases successful")
    
    return overall_success

def test_planner_agent():
    """Test enhanced planner agent with collection selection"""
    print_section("Enhanced Planner Agent Test")
    
    test_documents = [
        {
            "content": "Entwurf eines Gesetzes zur Änderung des Grundgesetzes Artikel 20",
            "description": "German constitutional law - should prefer bundesgesetze"
        },
        {
            "content": "Implementation of Commission Regulation (EU) 2021/2324 on fisheries",
            "description": "EU regulation - should include eu_law collection"
        },
        {
            "content": "Gesetzentwurf zur Umsetzung der EU-Richtlinie über Datenschutz",
            "description": "Mixed content - should use both collections"
        }
    ]
    
    try:
        planner = PlannerAgent()
        success_count = 0
        
        for i, test_doc in enumerate(test_documents):
            print(f"\n📋 Planning test {i+1}: {test_doc['description']}")
            
            try:
                planning_result = planner.plan_comprehensive(
                    task="Analyse Gesetzesentwurf auf Verfassungs- und EU-Rechtskonformität",
                    document_preview=test_doc["content"]
                )
                
                collections = planning_result["collections"]
                agent_sequence = planning_result["agent_sequence"]
                collection_weights = planning_result["collection_weights"]
                reasoning = planning_result["reasoning"]
                
                print(f"   Selected collections: {collections}")
                print(f"   Collection weights: {collection_weights}")
                print(f"   Agent sequence: {agent_sequence}")
                print(f"   Reasoning: {reasoning[:100]}...")
                
                # Validate planning results
                test_success = (
                    len(collections) > 0 and
                    len(agent_sequence) > 0 and
                    all(col in [QDRANT_COLLECTION, EU_LAW_COLLECTION] for col in collections)
                )
                
                print_result(f"Planning test {i+1}", test_success)
                
                if test_success:
                    success_count += 1
                    
            except Exception as e:
                print_result(f"Planning test {i+1}", False, f"Error: {e}")
        
        overall_success = success_count == len(test_documents)
        print_result("Overall planner agent test", overall_success,
                    f"{success_count}/{len(test_documents)} tests successful")
        
        return overall_success
        
    except Exception as e:
        print_result("Planner agent initialization", False, f"Error: {e}")
        return False

def test_constitution_agent():
    """Test enhanced constitution verifier with dual collections"""
    print_section("Enhanced Constitution EU Verifier Test")
    
    try:
        agent = ConstitutionEUVerifier()
        
        test_cases = [
            {
                "chunk": "Artikel 20 des Grundgesetzes besagt, dass Deutschland ein demokratischer Staat ist.",
                "collections": [QDRANT_COLLECTION],
                "description": "German constitutional text"
            },
            {
                "chunk": "Commission Regulation (EU) 2021/2324 establishes technical measures for fisheries.",
                "collections": [EU_LAW_COLLECTION],
                "description": "EU regulation text"
            },
            {
                "chunk": "Diese Bestimmung könnte gegen EU-Recht und das Grundgesetz verstoßen.",
                "collections": [QDRANT_COLLECTION, EU_LAW_COLLECTION],
                "description": "Mixed legal context"
            }
        ]
        
        success_count = 0
        for i, test_case in enumerate(test_cases):
            print(f"\n⚖️  Constitution test {i+1}: {test_case['description']}")
            
            try:
                # Test enhanced method
                finding, search_context = agent.run_with_collections(
                    chunk=test_case["chunk"],
                    collections=test_case["collections"]
                )
                
                print(f"   Issue found: {finding.issue}")
                print(f"   Confidence: {finding.confidence:.3f}")
                print(f"   Norm references: {len(finding.norm_refs)}")
                
                if finding.confidence_metrics:
                    print(f"   Overall confidence: {finding.confidence_metrics.overall_confidence:.3f}")
                    print(f"   Needs additional sources: {finding.confidence_metrics.needs_additional_sources}")
                    print(f"   Recommended actions: {len(finding.confidence_metrics.recommended_actions)}")
                
                # Check search context
                retrieved_docs = search_context.get("retrieved_documents", [])
                collections_used = set(doc.get("source_collection") for doc in retrieved_docs)
                print(f"   Collections found in results: {collections_used}")
                
                test_success = (
                    finding is not None and 
                    finding.confidence >= 0 and
                    len(retrieved_docs) > 0
                )
                
                print_result(f"Constitution test {i+1}", test_success)
                
                if test_success:
                    success_count += 1
                    
            except Exception as e:
                print_result(f"Constitution test {i+1}", False, f"Error: {e}")
        
        overall_success = success_count == len(test_cases)
        print_result("Overall constitution agent test", overall_success,
                    f"{success_count}/{len(test_cases)} tests successful")
        
        return overall_success
        
    except Exception as e:
        print_result("Constitution agent initialization", False, f"Error: {e}")
        return False

def test_feedback_loop():
    """Test feedback loop between agents"""
    print_section("Agent Feedback Loop Test")
    
    try:
        constitution_agent = ConstitutionEUVerifier()
        collision_agent = CollisionDetector()
        
        test_chunk = "Diese Norm könnte mit bestehenden EU-Vorschriften kollidieren."
        
        print(f"🔄 Testing feedback loop with chunk: '{test_chunk}'")
        
        # Step 1: Initial collision detection
        print("\n1. Initial collision detection...")
        initial_context = "Minimal context for low confidence simulation"
        collision_finding = collision_agent.run(test_chunk, initial_context)
        
        print(f"   Initial confidence: {collision_finding.confidence:.3f}")
        
        # Step 2: Request additional EU context if confidence is low
        if collision_finding.confidence < 0.7:
            print("\n2. Requesting additional EU law context...")
            additional_context = constitution_agent.request_additional_eu_law_context(
                test_chunk, 
                collision_finding.confidence
            )
            
            if additional_context:
                print(f"   Additional context length: {len(additional_context)} chars")
                
                # Step 3: Re-analyze with enhanced context
                print("\n3. Re-analyzing with enhanced context...")
                enhanced_context = initial_context + "\n\n" + additional_context
                enhanced_finding = collision_agent.run(test_chunk, enhanced_context)
                
                print(f"   Enhanced confidence: {enhanced_finding.confidence:.3f}")
                improvement = enhanced_finding.confidence - collision_finding.confidence
                print(f"   Confidence improvement: {improvement:.3f}")
                
                test_success = additional_context is not None
                print_result("Feedback loop execution", test_success,
                           f"Confidence improvement: {improvement:.3f}")
                
                return test_success
            else:
                print_result("Feedback loop execution", False, "No additional context provided")
                return False
        else:
            print_result("Feedback loop execution", True, "High confidence - no feedback needed")
            return True
            
    except Exception as e:
        print_result("Feedback loop test", False, f"Error: {e}")
        return False

def main():
    """Run all integration tests"""
    print_section("DUAL COLLECTION INTEGRATION TEST SUITE")
    print("Testing enhanced MAS legislative system with bundesgesetze + eu_law collections")
    
    test_results = []
    
    # Run all tests
    test_results.append(("Collection Availability", test_collection_availability()))
    test_results.append(("Dual Collection Search", test_dual_collection_search()))
    test_results.append(("Smart Collection Search", test_smart_collection_search()))
    test_results.append(("Enhanced Planner Agent", test_planner_agent()))
    test_results.append(("Enhanced Constitution Agent", test_constitution_agent()))
    test_results.append(("Agent Feedback Loops", test_feedback_loop()))
    
    # Summary
    print_section("TEST SUMMARY")
    
    passed_tests = sum(1 for _, success in test_results if success)
    total_tests = len(test_results)
    
    for test_name, success in test_results:
        status = "✅ PASS" if success else "❌ FAIL"
        print(f"{status} {test_name}")
    
    print(f"\n📊 Overall Result: {passed_tests}/{total_tests} tests passed")
    
    if passed_tests == total_tests:
        print("🎉 All tests passed! Dual collection integration is working correctly.")
        return True
    else:
        print("⚠️  Some tests failed. Check the output above for details.")
        return False

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
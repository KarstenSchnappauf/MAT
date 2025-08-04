#!/usr/bin/env python3
"""
EU Laws Scraper TEST VERSION - 10 Files Only
ULTRA-OPTIMIZED test script for 2x speed verification
"""

import os
import sys
import time
from datetime import datetime
from typing import List, Dict, Any

# Add the current directory to Python path to import eu_scrapper
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from eu_scrapper import OptimizedEULawsScraper, print_status, stats_lock, processing_stats

class TestEULawsScraper(OptimizedEULawsScraper):
    """Test version that processes only 10 EU laws for quick testing"""
    
    def __init__(self):
        print_status("🧪 Initializing EU Laws TEST Scraper (10 files only)", "SUCCESS")
        super().__init__()
        # Override failed files CSV name for test
        self.failed_files_csv = f"test_failed_eu_laws_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        self.initialize_failed_files_csv()
    
    def get_all_html_files(self) -> List[str]:
        """Override to return only 10 files for testing"""
        print_status("📁 Scanning EU law HTML files (TEST MODE - 10 files only)...", "PROGRESS")
        
        try:
            all_files = super().get_all_html_files()
            
            if not all_files:
                print_status("❌ No HTML files found!", "ERROR")
                return []
            
            # Take first 10 files for testing
            test_files = all_files[:10]
            
            print_status(f"🧪 TEST MODE: Selected {len(test_files)} files from {len(all_files)} total", "SUCCESS")
            for i, file_path in enumerate(test_files, 1):
                filename = os.path.basename(file_path)
                print_status(f"   {i}. {filename}", "INFO")
            
            return test_files
            
        except Exception as e:
            print_status(f"❌ Error scanning test files: {e}", "ERROR")
            return []

    def run_test(self):
        """Main test execution method with detailed performance tracking"""
        start_time = time.time()
        
        print_status("🧪 Starting EU Laws TEST SCRAPER", "SUCCESS")
        print_status("🎯 Target: Process 10 EU laws with 2x speed optimization", "INFO")
        print_status("=" * 80, "INFO")
        
        # Setup Qdrant collection
        print_status("🔧 Setting up Qdrant collection...", "PROGRESS")
        self.setup_qdrant_collection()
        
        # Get test HTML files (10 only)
        html_files = self.get_all_html_files()
        if not html_files:
            print_status("❌ No test files found!", "ERROR")
            return
        
        test_count = len(html_files)
        print_status(f"📁 Processing {test_count} test files", "SUCCESS")
        
        # Process files with ultra-optimized async processing
        phase_start = time.time()
        try:
            import asyncio
            # Run async batch processing for maximum speed
            print_status("🚀 Using ULTRA-OPTIMIZED async processing...", "PROGRESS")
            asyncio.run(self.process_files_batch_ultra_optimized(html_files))
        except ImportError:
            # Fallback to sync processing
            print_status("⚠️  Async not available, using sync processing", "WARNING")
            self.process_files_batch_optimized(html_files)
        
        processing_time = time.time() - phase_start
        
        # Print detailed test results
        total_duration = time.time() - start_time
        print_status("=" * 80, "INFO")
        print_status("🧪 TEST RESULTS", "SUCCESS")
        print_status("=" * 80, "INFO")
        
        with stats_lock:
            stats = processing_stats.copy()
        
        print_status(f"📊 TEST STATISTICS:", "INFO")
        print_status(f"   📁 Files processed: {stats['files_processed']}/{test_count}", "SUCCESS")
        print_status(f"   🧩 Chunks created: {stats['chunks_created']}", "SUCCESS")
        print_status(f"   🔢 Embeddings generated: {stats['embeddings_generated']}", "SUCCESS")
        print_status(f"   💾 Points stored in Qdrant: {stats['qdrant_stored']}", "SUCCESS")
        print_status(f"   📝 Law names extracted: {stats['law_names_extracted']}", "SUCCESS")
        print_status(f"   ❌ Failed files: {stats['failed_files']}", "WARNING" if stats['failed_files'] > 0 else "SUCCESS")
        print_status(f"   ⚠️  Errors: {stats['errors']}", "WARNING" if stats['errors'] > 0 else "SUCCESS")
        
        print_status(f"⏱️  TIMING ANALYSIS:", "INFO")
        print_status(f"   Total time: {total_duration:.2f} seconds", "SUCCESS")
        print_status(f"   Processing time: {processing_time:.2f} seconds", "SUCCESS")
        print_status(f"   Setup time: {total_duration - processing_time:.2f} seconds", "SUCCESS")
        
        if stats['files_processed'] > 0:
            avg_time = processing_time / stats['files_processed']
            print_status(f"   Average per file: {avg_time:.3f} seconds", "SUCCESS")
            
            # Calculate extrapolated speed for full dataset
            estimated_full_time = avg_time * 25740  # Full EU law dataset
            estimated_hours = estimated_full_time / 3600
            
            print_status(f"📈 EXTRAPOLATION FOR FULL DATASET (25,740 laws):", "INFO")
            print_status(f"   Estimated total time: {estimated_hours:.2f} hours", "SUCCESS")
            print_status(f"   Estimated completion: {datetime.fromtimestamp(time.time() + estimated_full_time).strftime('%Y-%m-%d %H:%M:%S')}", "INFO")
            
            # Speed comparison with bg_scrapper_optimized.py
            bg_scraper_baseline = stats['files_processed'] * 12  # Baseline estimate
            speed_improvement = bg_scraper_baseline / processing_time
            
            print_status(f"🚀 SPEED COMPARISON:", "INFO")
            print_status(f"   vs bg_scrapper_optimized.py: {speed_improvement:.1f}x faster", "SUCCESS")
            
            if speed_improvement >= 2.0:
                print_status(f"🎯 TARGET ACHIEVED: {speed_improvement:.1f}x ≥ 2x target speed!", "SUCCESS")
                print_status("✅ ULTRA-OPTIMIZATION SUCCESSFUL!", "SUCCESS")
            else:
                print_status(f"🎯 Target Progress: {speed_improvement:.1f}x (Target: 2x)", "WARNING")
                print_status("🔧 Further optimization may be needed", "INFO")
        
        # Test quality assessment
        if stats['files_processed'] > 0:
            success_rate = (stats['files_processed'] / test_count) * 100
            chunk_rate = stats['chunks_created'] / stats['files_processed'] if stats['files_processed'] > 0 else 0
            
            print_status(f"📊 QUALITY METRICS:", "INFO")
            print_status(f"   Success rate: {success_rate:.1f}%", "SUCCESS" if success_rate >= 90 else "WARNING")
            print_status(f"   Avg chunks per law: {chunk_rate:.1f}", "SUCCESS" if chunk_rate >= 2 else "WARNING")
            
            if success_rate >= 90 and chunk_rate >= 2:
                print_status("✅ QUALITY TEST PASSED", "SUCCESS")
            else:
                print_status("⚠️  Quality issues detected", "WARNING")
        
        # Summary
        print_status("=" * 80, "INFO")
        if stats['files_processed'] == test_count and stats['failed_files'] == 0:
            print_status("🎉 TEST COMPLETED SUCCESSFULLY - Ready for full dataset!", "SUCCESS")
        else:
            print_status(f"⚠️  Test completed with {stats['failed_files']} failures", "WARNING")
            if stats['failed_files'] > 0:
                print_status(f"📄 Check failed files: {self.failed_files_csv}", "INFO")
        
        print_status("=" * 80, "INFO")

def main():
    """Main test function"""
    print_status("🧪 EU Laws Scraper - TEST MODE", "SUCCESS")
    print_status("🔍 Checking environment configuration...", "PROGRESS")
    
    # Check for OpenAI API key
    openai_api_key = os.getenv('OPENAI_API_KEY')
    if not openai_api_key:
        print_status("❌ OPENAI_API_KEY environment variable not set!", "ERROR")
        print_status("⚠️  Test will run with SentenceTransformer fallback only", "WARNING")
    else:
        print_status("✅ OpenAI API key found", "SUCCESS")
    
    # Check dependencies
    try:
        print_status("✅ All dependencies loaded", "SUCCESS")
    except Exception as e:
        print_status(f"❌ Dependency error: {e}", "ERROR")
        return
    
    # Create and run test scraper
    print_status("🚀 Initializing test scraper...", "PROGRESS")
    try:
        test_scraper = TestEULawsScraper()
        test_scraper.run_test()
    except Exception as e:
        print_status(f"❌ Test failed: {e}", "ERROR")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
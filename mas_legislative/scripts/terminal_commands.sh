#!/bin/bash
# =============================================================================
# MAT - Multi-Agent Legislative Analysis System
# Terminal Commands für Enhanced Dual-Collection Features
# =============================================================================

set -e  # Exit on any error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
PURPLE='\033[0;35m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Helper functions
print_header() {
    echo -e "${CYAN}============================================================${NC}"
    echo -e "${CYAN}🔧 $1${NC}"
    echo -e "${CYAN}============================================================${NC}"
}

print_success() {
    echo -e "${GREEN}✅ $1${NC}"
}

print_error() {
    echo -e "${RED}❌ $1${NC}"
}

print_info() {
    echo -e "${BLUE}ℹ️  $1${NC}"
}

print_warning() {
    echo -e "${YELLOW}⚠️  $1${NC}"
}

# =============================================================================
# Environment Setup Commands
# =============================================================================

setup_conda_environment() {
    print_header "Setting up Conda Environment"
    
    # Check if conda is available
    if ! command -v conda &> /dev/null; then
        print_error "Conda is not installed. Please install Anaconda or Miniconda first."
        exit 1
    fi
    
    # Create mat environment
    print_info "Creating conda environment 'mat' with Python 3.9..."
    conda create -n mat python=3.9 -y
    
    print_info "Activating mat environment..."
    source "$(conda info --base)/etc/profile.d/conda.sh"
    conda activate mat
    
    print_info "Installing compatible dependencies..."
    pip install -r requirements_mat.txt
    
    print_success "Conda environment 'mat' successfully created and configured!"
    print_info "To activate: conda activate mat"
}

setup_environment_file() {
    print_header "Environment Configuration"
    
    ENV_FILE="/Users/karsten/MAT/.env"
    
    if [[ -f "$ENV_FILE" ]]; then
        print_warning "Environment file already exists: $ENV_FILE"
        read -p "Do you want to overwrite it? (y/N): " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            print_info "Keeping existing environment file."
            return
        fi
    fi
    
    print_info "Creating environment configuration..."
    
    # Prompt for OpenAI API Key
    read -p "Enter your OpenAI API Key: " -s OPENAI_KEY
    echo
    
    # Create .env file
    cat > "$ENV_FILE" << EOF
# OpenAI Configuration
OPENAI_API_KEY=$OPENAI_KEY

# Qdrant Configuration
QDRANT_HOST=localhost
QDRANT_PORT=6333

# Model Configuration
PLANNER_MODEL=o3
AGENT_MODEL=gpt-4o
EMBEDDING_MODEL=text-embedding-3-large

# Retrieval Configuration
TOP_K=8
CONFIDENCE_LOW=0.6
CONFIDENCE_WARN=0.75

# Processing Configuration
MAX_CHUNK_TOKENS=800
CHUNK_OVERLAP=50

# Output Configuration
OUTPUT_REPORT=report.md
EOF
    
    print_success "Environment file created: $ENV_FILE"
}

# =============================================================================
# Qdrant Database Commands
# =============================================================================

start_qdrant() {
    print_header "Starting Qdrant Vector Database"
    
    # Check if Docker is running
    if ! docker info &> /dev/null; then
        print_error "Docker is not running. Please start Docker first."
        exit 1
    fi
    
    print_info "Starting Qdrant container..."
    
    # Create storage directory
    mkdir -p qdrant_storage
    
    # Start Qdrant with persistent storage
    docker run -d \
        --name qdrant-mat \
        -p 6333:6333 \
        -v "$(pwd)/qdrant_storage:/qdrant/storage" \
        qdrant/qdrant
    
    # Wait for Qdrant to be ready
    print_info "Waiting for Qdrant to be ready..."
    for i in {1..30}; do
        if curl -s http://localhost:6333/health &> /dev/null; then
            print_success "Qdrant is running and ready!"
            return
        fi
        sleep 2
    done
    
    print_error "Qdrant failed to start within 60 seconds."
    exit 1
}

stop_qdrant() {
    print_header "Stopping Qdrant Vector Database"
    
    if docker ps | grep -q qdrant-mat; then
        print_info "Stopping Qdrant container..."
        docker stop qdrant-mat
        docker rm qdrant-mat
        print_success "Qdrant stopped and removed."
    else
        print_info "Qdrant container is not running."
    fi
}

check_collections() {
    print_header "Checking Available Collections"
    
    if ! curl -s http://localhost:6333/health &> /dev/null; then
        print_error "Qdrant is not running. Start it first with: $0 start-qdrant"
        exit 1
    fi
    
    print_info "Fetching collection information..."
    
    # Get collections
    COLLECTIONS=$(curl -s http://localhost:6333/collections | jq -r '.result.collections[].name' 2>/dev/null || echo "")
    
    if [[ -z "$COLLECTIONS" ]]; then
        print_warning "No collections found. You may need to create them first."
        print_info "To create collections:"
        print_info "  - German law: cd ../BG_scrapper && python bg_scrapper_optimized.py"
        print_info "  - EU law: cd ../eu_law && python eu_scrapper.py"
    else
        print_success "Available collections:"
        echo "$COLLECTIONS" | while read -r collection; do
            if [[ -n "$collection" ]]; then
                echo -e "  ${GREEN}📚 $collection${NC}"
                
                # Get collection info
                INFO=$(curl -s "http://localhost:6333/collections/$collection" | jq -r '.result.points_count' 2>/dev/null || echo "unknown")
                echo -e "    ${BLUE}📊 Points: $INFO${NC}"
            fi
        done
    fi
}

# =============================================================================
# Testing Commands
# =============================================================================

test_dual_collection_integration() {
    print_header "Testing Dual-Collection Integration"
    
    # Check environment
    if [[ "$CONDA_DEFAULT_ENV" != "mat" ]]; then
        print_warning "Not in 'mat' conda environment. Activating..."
        source "$(conda info --base)/etc/profile.d/conda.sh"
        conda activate mat
    fi
    
    print_info "Running comprehensive integration tests..."
    
    if python test_dual_collection_integration.py; then
        print_success "All integration tests passed!"
    else
        print_error "Some integration tests failed. Check the output above."
        exit 1
    fi
}

test_collection_search() {
    print_header "Testing Collection Search Functions"
    
    # Check environment
    if [[ "$CONDA_DEFAULT_ENV" != "mat" ]]; then
        source "$(conda info --base)/etc/profile.d/conda.sh"
        conda activate mat
    fi
    
    print_info "Testing dual collection search..."
    
    # Clean problematic paths
    export PYTHONPATH=""
    
    python -c "
from tools.retrieval import dual_collection_search, get_available_collections, validate_collection_access

# Test collection availability
print('🔍 Available collections:', get_available_collections())
print('✅ Collection access:', validate_collection_access(['bundesgesetze', 'eu_law']))

# Test dual collection search
try:
    results = dual_collection_search(
        query='EU-Richtlinie Datenschutz Grundgesetz',
        collections=['bundesgesetze', 'eu_law'],
        top_k=3
    )
    print(f'🎯 Found {len(results)} results from dual collection search')
    
    # Show collection distribution
    collections_found = set(r.get('source_collection', 'unknown') for r in results)
    print(f'📚 Collections represented: {collections_found}')
    
except Exception as e:
    print(f'❌ Error: {e}')
    "
    
    print_success "Collection search test completed."
}

test_agent_confidence() {
    print_header "Testing Agent Confidence Assessment"
    
    if [[ "$CONDA_DEFAULT_ENV" != "mat" ]]; then
        source "$(conda info --base)/etc/profile.d/conda.sh"
        conda activate mat
    fi
    
    print_info "Testing agent confidence metrics..."
    
    # Clean problematic paths
    export PYTHONPATH=""
    
    python -c "
from agents.constitution_eu_verifier import ConstitutionEUVerifier

agent = ConstitutionEUVerifier()

# Test with a sample legal text
test_chunk = 'Diese Bestimmung könnte gegen EU-Recht und das Grundgesetz verstoßen.'

try:
    finding, context = agent.run_with_collections(
        chunk=test_chunk,
        collections=['bundesgesetze', 'eu_law']
    )
    
    print(f'🎯 Analysis result:')
    print(f'   Issue: {finding.issue[:100]}...')
    print(f'   Confidence: {finding.confidence:.2f}')
    
    if finding.confidence_metrics:
        print(f'   Overall confidence: {finding.confidence_metrics.overall_confidence:.2f}')
        print(f'   Needs additional sources: {finding.confidence_metrics.needs_additional_sources}')
        print(f'   Recommended actions: {len(finding.confidence_metrics.recommended_actions)}')
    
    print(f'📊 Context: {len(context.get(\"retrieved_documents\", []))} documents retrieved')
    
except Exception as e:
    print(f'❌ Error: {e}')
    "
    
    print_success "Agent confidence test completed."
}

# =============================================================================
# Analysis Commands
# =============================================================================

run_analysis() {
    print_header "Running Legislative Analysis"
    
    local PDF_FILE="$1"
    local OUTPUT_FILE="${2:-analysis_report.md}"
    
    if [[ -z "$PDF_FILE" ]]; then
        print_error "Usage: $0 analyze <pdf_file> [output_file]"
        exit 1
    fi
    
    if [[ ! -f "$PDF_FILE" ]]; then
        print_error "PDF file not found: $PDF_FILE"
        exit 1
    fi
    
    # Check environment
    if [[ "$CONDA_DEFAULT_ENV" != "mat" ]]; then
        print_warning "Not in 'mat' conda environment. Activating..."
        source "$(conda info --base)/etc/profile.d/conda.sh"
        conda activate mat
    fi
    
    print_info "Analyzing document: $PDF_FILE"
    print_info "Output will be saved to: $OUTPUT_FILE"
    
    # Change to correct directory where main.py is located
    cd "$(dirname "$0")/.."
    
    if python main.py "$PDF_FILE" -o "$OUTPUT_FILE"; then
        print_success "Analysis completed successfully!"
        print_info "Report saved to: $OUTPUT_FILE"
        
        # Show brief summary
        if [[ -f "$OUTPUT_FILE" ]]; then
            print_info "Report preview:"
            head -20 "$OUTPUT_FILE" | sed 's/^/  /'
            echo -e "  ${BLUE}... (truncated)${NC}"
        fi
    else
        print_error "Analysis failed. Check the output above for details."
        exit 1
    fi
}

quick_collection_check() {
    print_header "Quick Collection Health Check"
    
    if [[ "$CONDA_DEFAULT_ENV" != "mat" ]]; then
        source "$(conda info --base)/etc/profile.d/conda.sh"
        conda activate mat
    fi
    
    # Clean problematic paths before running Python
    export PYTHONPATH=""
    
    python -c "
from tools.retrieval import smart_collection_search

# Test query
query = 'Verfassungskonformität EU-Recht'
collections = ['bundesgesetze', 'eu_law']

try:
    result = smart_collection_search(
        query=query,
        collections=collections,
        confidence_threshold=0.7
    )
    
    print(f'🎯 Query: \"{query}\"')
    print(f'📚 Collections: {collections}')
    print(f'📊 Results: {len(result[\"results\"])} total')
    print(f'🎯 High confidence results: {len(result[\"high_confidence_results\"])}')
    print(f'📈 Overall confidence: {result[\"confidence_metrics\"][\"overall_confidence\"]:.2f}')
    print(f'🔍 Needs additional search: {result[\"needs_additional_search\"]}')
    
    if result['recommended_additional_collections']:
        print(f'💡 Recommended additional collections: {result[\"recommended_additional_collections\"]}')
    
    print('✅ Collection health check passed!')
    
except Exception as e:
    print(f'❌ Collection health check failed: {e}')
    "
}

# =============================================================================
# Monitoring Commands
# =============================================================================

monitor_system() {
    print_header "System Health Monitor"
    
    print_info "Checking system components..."
    
    # Check Conda environment
    if [[ "$CONDA_DEFAULT_ENV" == "mat" ]]; then
        print_success "Conda environment: mat (active)"
    else
        print_warning "Conda environment: $CONDA_DEFAULT_ENV (should be 'mat')"
    fi
    
    # Check Qdrant
    if curl -s http://localhost:6333/health &> /dev/null; then
        print_success "Qdrant: Running"
        
        # Get Qdrant info
        QDRANT_VERSION=$(curl -s http://localhost:6333/ | jq -r '.version' 2>/dev/null || echo "unknown")
        print_info "Qdrant version: $QDRANT_VERSION"
    else
        print_error "Qdrant: Not running"
    fi
    
    # Check environment file
    if [[ -f "/Users/karsten/MAT/.env" ]]; then
        print_success "Environment file: Found"
    else
        print_warning "Environment file: Missing"
    fi
    
    # Check Python packages
    if [[ "$CONDA_DEFAULT_ENV" == "mat" ]]; then
        if python -c "import langchain, qdrant_client, openai" &> /dev/null; then
            print_success "Python packages: Available"
        else
            print_error "Python packages: Missing dependencies"
        fi
    fi
    
    # Run quick collection check
    print_info "Running quick collection check..."
    quick_collection_check
}

# =============================================================================
# Utility Commands
# =============================================================================

show_logs() {
    print_header "Recent System Logs"
    
    # Show Docker logs if Qdrant is running
    if docker ps | grep -q qdrant-mat; then
        print_info "Qdrant container logs (last 20 lines):"
        docker logs --tail 20 qdrant-mat | sed 's/^/  /'
    fi
    
    # Show Python logs if available
    if [[ -f "mas_legislative.log" ]]; then
        print_info "Application logs (last 20 lines):"
        tail -20 mas_legislative.log | sed 's/^/  /'
    fi
}

cleanup() {
    print_header "System Cleanup"
    
    read -p "This will stop Qdrant and clean up temporary files. Continue? (y/N): " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        print_info "Cleanup cancelled."
        return
    fi
    
    # Stop Qdrant
    stop_qdrant
    
    # Clean up temporary files
    print_info "Cleaning up temporary files..."
    rm -rf __pycache__ .pytest_cache *.pyc *.log
    
    print_success "Cleanup completed."
}

# =============================================================================
# Help and Usage
# =============================================================================

show_help() {
    cat << EOF
${CYAN}=============================================================================
🔧 MAT - Multi-Agent Legislative Analysis System
Enhanced Dual-Collection Features - Terminal Commands
=============================================================================${NC}

${YELLOW}Environment Setup:${NC}
  setup-conda         Create and configure conda environment
  setup-env          Configure environment variables (.env file)

${YELLOW}Database Management:${NC}
  start-qdrant       Start Qdrant vector database
  stop-qdrant        Stop Qdrant vector database
  check-collections  List available collections and their status

${YELLOW}Testing:${NC}
  test-integration   Run comprehensive dual-collection integration tests
  test-search        Test collection search functions
  test-confidence    Test agent confidence assessment
  health-check       Quick system health check

${YELLOW}Analysis:${NC}
  analyze <pdf> [output]  Run full legislative analysis
  
${YELLOW}Monitoring:${NC}
  monitor            System health monitor
  logs               Show recent system logs

${YELLOW}Utilities:${NC}
  cleanup            Stop services and clean up temporary files
  help               Show this help message

${YELLOW}Examples:${NC}
  $0 setup-conda                    # Setup conda environment
  $0 start-qdrant                   # Start database
  $0 test-integration               # Run all tests
  $0 analyze document.pdf report.md # Analyze document
  $0 monitor                        # Check system health

${YELLOW}Quick Start:${NC}
  1. $0 setup-conda
  2. $0 setup-env
  3. $0 start-qdrant
  4. $0 check-collections
  5. $0 test-integration
  6. $0 analyze your_document.pdf

EOF
}

# =============================================================================
# Main Command Router
# =============================================================================

main() {
    case "${1:-help}" in
        "setup-conda")
            setup_conda_environment
            ;;
        "setup-env")
            setup_environment_file
            ;;
        "start-qdrant")
            start_qdrant
            ;;
        "stop-qdrant")
            stop_qdrant
            ;;
        "check-collections")
            check_collections
            ;;
        "test-integration")
            test_dual_collection_integration
            ;;
        "test-search")
            test_collection_search
            ;;
        "test-confidence")
            test_agent_confidence
            ;;
        "health-check")
            quick_collection_check
            ;;
        "analyze")
            run_analysis "$2" "$3"
            ;;
        "monitor")
            monitor_system
            ;;
        "logs")
            show_logs
            ;;
        "cleanup")
            cleanup
            ;;
        "help"|"--help"|"-h")
            show_help
            ;;
        *)
            print_error "Unknown command: $1"
            echo
            show_help
            exit 1
            ;;
    esac
}

# Run main function with all arguments
main "$@"
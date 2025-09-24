import time
import json
from datetime import datetime
from typing import Any, Dict, List, Optional
from enum import Enum
from mas_legislative.utils.runlog import append_record, get_default_audit_path
from mas_legislative.agents.base import RunRecord, MetaInfo, AuditLogLevel, Finding

class LogLevel(Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    SUCCESS = "SUCCESS"
    WARNING = "WARNING"
    ERROR = "ERROR"

class Colors:
    """ANSI color codes for terminal output"""
    RESET = '\033[0m'
    BOLD = '\033[1m'
    
    # Standard colors
    BLACK = '\033[30m'
    RED = '\033[31m'
    GREEN = '\033[32m'
    YELLOW = '\033[33m'
    BLUE = '\033[34m'
    MAGENTA = '\033[35m'
    CYAN = '\033[36m'
    WHITE = '\033[37m'
    
    # Bright colors
    BRIGHT_BLACK = '\033[90m'
    BRIGHT_RED = '\033[91m'
    BRIGHT_GREEN = '\033[92m'
    BRIGHT_YELLOW = '\033[93m'
    BRIGHT_BLUE = '\033[94m'
    BRIGHT_MAGENTA = '\033[95m'
    BRIGHT_CYAN = '\033[96m'
    BRIGHT_WHITE = '\033[97m'
    
    # Background colors
    BG_BLACK = '\033[40m'
    BG_RED = '\033[41m'
    BG_GREEN = '\033[42m'
    BG_YELLOW = '\033[43m'
    BG_BLUE = '\033[44m'
    BG_MAGENTA = '\033[45m'
    BG_CYAN = '\033[46m'
    BG_WHITE = '\033[47m'

class AgentLogger:
    """Enhanced logger for Multi-Agent System with detailed tracking"""
    
    def __init__(self):
        self.start_time = time.time()
        self.current_step = 0
        self.total_steps = 0
        self.agent_timings = {}
        self.workflow_state = {}
        
        # Agent-specific emojis and colors
        self.agent_config = {
            # Canonical keys (normalized, see _resolve_agent_style)
            "PLANNER": {"emoji": "🧠", "color": Colors.BRIGHT_BLUE},
            "RETRIEVAL": {"emoji": "🔍", "color": Colors.BRIGHT_CYAN},
            "CONSTITUTIONEUVERIFIER": {"emoji": "⚖️", "color": Colors.BRIGHT_YELLOW},
            "CONSTITUTION_EU_VERIFIER": {"emoji": "⚖️", "color": Colors.BRIGHT_YELLOW},
            "ADVANCEDCOLLISIONDETECTOR": {"emoji": "⚡", "color": Colors.BRIGHT_RED},
            "COLLISION_DETECTOR": {"emoji": "⚡", "color": Colors.BRIGHT_RED},
            "ADVANCEDDELEGATIONCHECKER": {"emoji": "📋", "color": Colors.BRIGHT_MAGENTA},
            "DELEGATION_CHECKER": {"emoji": "📋", "color": Colors.BRIGHT_MAGENTA},
            "ADVANCEDTEMPORALLOGICAGENT": {"emoji": "⏰", "color": Colors.BRIGHT_GREEN},
            "ADVANCED_TEMPORAL_AGENT": {"emoji": "⏰", "color": Colors.BRIGHT_GREEN},
            "TEMPORAL_AGENT": {"emoji": "⏰", "color": Colors.BRIGHT_GREEN},
            "ADVANCEDSTRUCTUREAGENT": {"emoji": "🏗️", "color": Colors.CYAN},
            "ADVANCED_STRUCTURE_AGENT": {"emoji": "🏗️", "color": Colors.CYAN},
            "STRUCTURE_AGENT": {"emoji": "🏗️", "color": Colors.CYAN},
            "ADVANCEDLANGUAGEREVIEWER": {"emoji": "📝", "color": Colors.MAGENTA},
            "ADVANCED_LANGUAGE_REVIEWER": {"emoji": "📝", "color": Colors.MAGENTA},
            "LANGUAGE_REVIEWER": {"emoji": "📝", "color": Colors.MAGENTA},
            "FUNDAMENTALRIGHTSAGENT": {"emoji": "🛡️", "color": Colors.BRIGHT_BLUE},
            "FUNDAMENTAL_RIGHTS_AGENT": {"emoji": "🛡️", "color": Colors.BRIGHT_BLUE},
            "COMPETENCEAGENT": {"emoji": "🎯", "color": Colors.BRIGHT_WHITE},
            "COMPETENCE_AGENT": {"emoji": "🎯", "color": Colors.BRIGHT_WHITE},
            "EXPLAINER": {"emoji": "📄", "color": Colors.BRIGHT_WHITE},
            "EVAL": {"emoji": "🧪", "color": Colors.BRIGHT_CYAN},
            "WORKFLOW": {"emoji": "🔄", "color": Colors.GREEN},
            "SYSTEM": {"emoji": "⚙️", "color": Colors.YELLOW}
        }
        # Deterministic palette for unknown agents
        self._palette = [
            Colors.BRIGHT_RED,
            Colors.BRIGHT_GREEN,
            Colors.BRIGHT_YELLOW,
            Colors.BRIGHT_BLUE,
            Colors.BRIGHT_MAGENTA,
            Colors.BRIGHT_CYAN,
            Colors.BRIGHT_WHITE,
        ]
    
    def _get_timestamp(self) -> str:
        """Get formatted timestamp with date"""
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    
    def _get_elapsed_time(self) -> str:
        """Get elapsed time since start"""
        elapsed = time.time() - self.start_time
        return f"{elapsed:.2f}s"
    
    def _normalize_key(self, name: str) -> str:
        try:
            return "".join(ch for ch in name.upper() if ch.isalnum() or ch in {"_"})
        except Exception:
            return str(name).upper()

    def _resolve_agent_style(self, agent_name: str) -> Dict[str, str]:
        key = self._normalize_key(agent_name)
        # Direct match
        if key in self.agent_config:
            return self.agent_config[key]
        # Fuzzy: remove underscores and retry
        key2 = key.replace("_", "")
        for k, v in self.agent_config.items():
            kk = self._normalize_key(k).replace("_", "")
            if kk == key2:
                return v
        # Deterministic color assignment
        try:
            idx = abs(hash(key2)) % len(self._palette)
            return {"emoji": "🤖", "color": self._palette[idx]}
        except Exception:
            return {"emoji": "🤖", "color": Colors.WHITE}

    def _format_agent_header(self, agent_name: str, action: str) -> str:
        """Format agent header with emoji and colors"""
        style = self._resolve_agent_style(agent_name)
        emoji = style.get("emoji", "🤖")
        color = style.get("color", Colors.WHITE)
        
        timestamp = self._get_timestamp()
        elapsed = self._get_elapsed_time()
        
        header = f"{color}{Colors.BOLD}{emoji} [{timestamp}] {agent_name}:{Colors.RESET} {action}"
        return header
    
    def _format_data(self, data: Any, indent: int = 2) -> str:
        """Format data for display with proper indentation"""
        if isinstance(data, dict):
            if len(data) == 0:
                return "{}"
            formatted = "{\n"
            for key, value in data.items():
                if isinstance(value, str) and len(value) > 100:
                    # Truncate long strings
                    value_str = f'"{value[:100]}..."'
                elif isinstance(value, (dict, list)):
                    value_str = self._format_data(value, indent + 2)
                else:
                    value_str = json.dumps(value, ensure_ascii=False)
                
                formatted += " " * indent + f'"{key}": {value_str},\n'
            formatted = formatted.rstrip(',\n') + "\n" + " " * (indent-2) + "}"
            return formatted
        elif isinstance(data, list):
            if len(data) == 0:
                return "[]"
            if len(data) > 3:
                return f"[{len(data)} items: {data[0]}, {data[1]}, ...]"
            return json.dumps(data, ensure_ascii=False, indent=2)
        else:
            return json.dumps(data, ensure_ascii=False)
    
    def _print_with_indent(self, message: str, indent: int = 0):
        """Print message with proper indentation"""
        indent_str = "  " * indent
        for line in message.split('\n'):
            print(f"{indent_str}{line}")
        # Mirror console output as lightweight audit event (not a RunRecord/Finding)
        try:
            append_audit_event({
                "type": "cli_log",
                "message": message[:1000],
            })
        except Exception:
            pass
    
    def log_workflow_start(self, pdf_path: str, output_path: str):
        """Log workflow initialization"""
        print(f"\n{Colors.BRIGHT_GREEN}{'='*80}{Colors.RESET}")
        print(f"{Colors.BRIGHT_GREEN}{Colors.BOLD}🚀 MULTI-AGENT LEGISLATIVE ANALYSIS STARTED{Colors.RESET}")
        print(f"{Colors.BRIGHT_GREEN}{'='*80}{Colors.RESET}")
        
        header = self._format_agent_header("SYSTEM", "Initializing workflow")
        print(header)
        self._print_with_indent(f"{Colors.CYAN}📄 Input PDF:{Colors.RESET} {pdf_path}", 1)
        self._print_with_indent(f"{Colors.CYAN}📝 Output Report:{Colors.RESET} {output_path}", 1)
        self._print_with_indent(f"{Colors.CYAN}⏱️  Started at:{Colors.RESET} {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", 1)
        print()
    
    def log_agent_start(self, agent_name: str, action: str, input_data: Dict[str, Any] = None):
        """Log agent start with input data"""
        header = self._format_agent_header(agent_name, f"Starting {action}")
        print(header)
        
        # Expose a minimal shared context hook for retrieval seeds (used by _expand_query_intelligently)
        try:
            ctx = {}
            if isinstance(input_data, dict):
                # accept nested scratchpad.shared_context or state.shared_context
                sc = input_data.get("shared_context") or {}
                if not sc and isinstance(input_data.get("scratchpad"), dict):
                    sc = (input_data.get("scratchpad") or {}).get("shared_context") or {}
                if isinstance(sc, dict):
                    self.CURRENT_SHARED_CONTEXT = sc  # type: ignore[attr-defined]
        except Exception:
            pass

        if input_data:
            self._print_with_indent(f"{Colors.BRIGHT_BLACK}📥 Input Data:{Colors.RESET}", 1)
            formatted_input = self._format_data(input_data)
            self._print_with_indent(formatted_input, 2)
        
        # Start timing for this agent
        self.agent_timings[f"{agent_name}_{action}"] = time.time()
    
    def log_agent_reasoning(self, agent_name: str, reasoning: str, context: Dict[str, Any] = None):
        """Log agent reasoning process"""
        header = self._format_agent_header(agent_name, "Reasoning")
        print(header)
        
        self._print_with_indent(f"{Colors.BRIGHT_BLACK}🧠 Thought Process:{Colors.RESET}", 1)
        self._print_with_indent(f"{Colors.WHITE}{reasoning}{Colors.RESET}", 2)
        
        if context:
            self._print_with_indent(f"{Colors.BRIGHT_BLACK}📋 Context:{Colors.RESET}", 1)
            formatted_context = self._format_data(context)
            self._print_with_indent(formatted_context, 2)

    def log_agent_ai_message(self, agent_name: str, message: str, kind: str = "assistant", meta: Dict[str, Any] = None):
        """Log an AI message emitted by an agent (e.g., LLM output)."""
        header = self._format_agent_header(agent_name, f"AI Message ({kind})")
        print(header)
        preview = message if len(message) <= 1200 else (message[:1200] + "…")
        self._print_with_indent(f"{Colors.BRIGHT_BLACK}💬 Content:{Colors.RESET}", 1)
        self._print_with_indent(preview, 2)
        if meta:
            self._print_with_indent(f"{Colors.BRIGHT_BLACK}ℹ️  Meta:{Colors.RESET}", 1)
            formatted_meta = self._format_data(meta)
            self._print_with_indent(formatted_meta, 2)
    
    def log_agent_progress(self, agent_name: str, step: str, details: str = None):
        """Log agent progress step"""
        header = self._format_agent_header(agent_name, f"Progress: {step}")
        print(header)
        
        if details:
            self._print_with_indent(f"{Colors.BRIGHT_BLACK}ℹ️  Details:{Colors.RESET} {details}", 1)
    
    def log_agent_output(self, agent_name: str, action: str, output_data: Dict[str, Any], 
                        performance_metrics: Dict[str, Any] = None):
        """Log agent completion with output data and performance"""
        # Calculate timing
        timing_key = f"{agent_name}_{action}"
        duration = 0
        if timing_key in self.agent_timings:
            duration = time.time() - self.agent_timings[timing_key]
            del self.agent_timings[timing_key]
        
        header = self._format_agent_header(agent_name, f"Completed {action}")
        print(header)
        
        # Show performance first
        if performance_metrics or duration > 0:
            self._print_with_indent(f"{Colors.BRIGHT_BLACK}⚡ Performance:{Colors.RESET}", 1)
            if duration > 0:
                self._print_with_indent(f"Duration: {Colors.GREEN}{duration:.3f}s{Colors.RESET}", 2)
            if performance_metrics:
                for metric, value in performance_metrics.items():
                    self._print_with_indent(f"{metric}: {Colors.YELLOW}{value}{Colors.RESET}", 2)
        
        # Show output data
        if output_data:
            self._print_with_indent(f"{Colors.BRIGHT_BLACK}📤 Output Data:{Colors.RESET}", 1)
            formatted_output = self._format_data(output_data)
            self._print_with_indent(formatted_output, 2)
        
        # Standardized audit event passthrough
        try:
            from mas_legislative.utils.runlog import append_audit_event
            append_audit_event({
                "type": "agent_output",
                "agent": agent_name,
                "action": action,
                "preview": str(output_data)[:400],
            })
        except Exception:
            pass

        print()  # Add spacing after agent completion
    
    def log_retrieval_results(self, query: str, results: List[Dict], search_type: str = "hybrid"):
        """Log detailed retrieval results"""
        header = self._format_agent_header("RETRIEVAL", f"Search Results ({search_type})")
        print(header)
        
        self._print_with_indent(f"{Colors.BRIGHT_BLACK}🔍 Query:{Colors.RESET} {query[:100]}{'...' if len(query) > 100 else ''}", 1)
        self._print_with_indent(f"{Colors.BRIGHT_BLACK}📊 Results Found:{Colors.RESET} {Colors.GREEN}{len(results)}{Colors.RESET}", 1)
        
        if results:
            self._print_with_indent(f"{Colors.BRIGHT_BLACK}🎯 Top Results:{Colors.RESET}", 1)
            for i, result in enumerate(results[:3]):  # Show top 3 results
                score = result.get('score', 'N/A')
                content = result.get('content', result.get('text', ''))[:150]
                if len(content) > 150:
                    content += "..."
                
                self._print_with_indent(f"{Colors.CYAN}#{i+1}{Colors.RESET} (Score: {Colors.YELLOW}{score}{Colors.RESET})", 2)
                self._print_with_indent(f"{Colors.WHITE}{content}{Colors.RESET}", 3)
        # Standardized audit event for RFI telemetry
        try:
            from mas_legislative.utils.runlog import append_audit_event
            append_audit_event({
                "type": "retrieval_log",
                "query": query[:200],
                "search_type": search_type,
                "top_norms": [float(r.get("normalized_score", 0.0) or 0.0) for r in results[:5] if isinstance(r, dict)],
            })
        except Exception:
            pass
        print()
    
    def log_step_progress(self, current_step: int, total_steps: int, step_description: str):
        """Log overall workflow step progress"""
        self.current_step = current_step
        self.total_steps = total_steps
        
        progress_percent = (current_step / total_steps) * 100 if total_steps > 0 else 0
        progress_bar = "█" * int(progress_percent / 5) + "░" * (20 - int(progress_percent / 5))
        
        header = self._format_agent_header("WORKFLOW", f"Step {current_step}/{total_steps}")
        print(header)
        
        self._print_with_indent(f"{Colors.BRIGHT_BLACK}📋 Description:{Colors.RESET} {step_description}", 1)
        self._print_with_indent(f"{Colors.BRIGHT_BLACK}📈 Progress:{Colors.RESET} [{Colors.GREEN}{progress_bar}{Colors.RESET}] {progress_percent:.1f}%", 1)
        print()
    
    def log_error(self, agent_name: str, error: Exception, context: Dict[str, Any] = None):
        """Log error with context"""
        header = self._format_agent_header(agent_name, f"ERROR: {type(error).__name__}")
        print(f"{Colors.RED}{header}{Colors.RESET}")
        
        self._print_with_indent(f"{Colors.RED}❌ Error Message:{Colors.RESET} {str(error)}", 1)
        
        if context:
            self._print_with_indent(f"{Colors.BRIGHT_BLACK}📋 Error Context:{Colors.RESET}", 1)
            formatted_context = self._format_data(context)
            self._print_with_indent(formatted_context, 2)
        print()
    
    def log_workflow_complete(self, total_findings: int, report_path: str):
        """Log workflow completion"""
        total_duration = time.time() - self.start_time
        total_minutes = total_duration / 60.0
        
        print(f"\n{Colors.BRIGHT_GREEN}{'='*80}{Colors.RESET}")
        print(f"{Colors.BRIGHT_GREEN}{Colors.BOLD}✅ ANALYSIS COMPLETED SUCCESSFULLY{Colors.RESET}")
        print(f"{Colors.BRIGHT_GREEN}{'='*80}{Colors.RESET}")
        
        header = self._format_agent_header("SYSTEM", "Workflow completed")
        print(header)
        
        self._print_with_indent(f"{Colors.CYAN}📊 Total Findings:{Colors.RESET} {Colors.GREEN}{total_findings}{Colors.RESET}", 1)
        self._print_with_indent(f"{Colors.CYAN}📝 Report Saved:{Colors.RESET} {report_path}", 1)
        self._print_with_indent(f"{Colors.CYAN}⏱️  Gesamtdauer:{Colors.RESET} {Colors.GREEN}{total_minutes:.2f} min{Colors.RESET}", 1)
        # LLM token totals (if available)
        try:
            from mas_legislative.utils.audit import get_llm_token_totals
            t = get_llm_token_totals()
            self._print_with_indent(f"{Colors.CYAN}🧮 LLM input:{Colors.RESET} {Colors.YELLOW}{t.get('input_tokens',0)}{Colors.RESET}", 1)
            self._print_with_indent(f"{Colors.CYAN}🧮 LLM output:{Colors.RESET} {Colors.YELLOW}{t.get('output_tokens',0)}{Colors.RESET}", 1)
            try:
                from mas_legislative.utils.runlog import append_audit_event
                append_audit_event({
                    "type": "llm_token_totals",
                    "input_tokens": int(t.get('input_tokens', 0)),
                    "output_tokens": int(t.get('output_tokens', 0)),
                    "calls": int(t.get('calls', 0)),
                })
            except Exception:
                pass
        except Exception:
            pass
        # Emit a compact one-liner for machine-parsing
        self._print_with_indent(f"DURATION_MINUTES={total_minutes:.3f}", 1)
        self._print_with_indent(f"{Colors.CYAN}🏁 Completed at:{Colors.RESET} {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", 1)
        try:
            from mas_legislative.config import REPORT_MIN_CRR, REPORT_MIN_DEA
            self._print_with_indent(f"Gating thresholds — CRR>={REPORT_MIN_CRR}, DEA>={REPORT_MIN_DEA}", 1)
        except Exception:
            pass
        
        print(f"{Colors.BRIGHT_GREEN}{'='*80}{Colors.RESET}\n")

# Global logger instance
logger = AgentLogger()
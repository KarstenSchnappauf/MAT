import os
import hashlib
from typing import Dict, List, Optional, Tuple

PROMPTS_ROOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), "prompts")


class PromptBundle:
    def __init__(
        self,
        text: str,
        params: Dict[str, str],
        includes: List[str],
        placeholders: List[str],
        files: List[str],
        prompt_hash: str,
    ) -> None:
        self.text = text
        self.params = params
        self.includes = includes
        self.placeholders = placeholders
        self.files = files
        self.hash = prompt_hash


def _read_file(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _parse_header(lines: List[str]) -> Tuple[Dict[str, str], List[str], List[str], int]:
    """Parse header lines beginning with '#'. Returns (params, includes, placeholders, body_start_idx)."""
    params: Dict[str, str] = {}
    includes: List[str] = []
    placeholders: List[str] = []
    idx = 0
    for i, line in enumerate(lines):
        if not line.startswith("#"):
            idx = i
            break
        low = line.strip().lower()
        if low.startswith("# params:"):
            # e.g., # params: temperature=0.0; top_p=1; max_tokens=2000; mode=long; language=de
            kvs = line.split(":", 1)[1].strip().split(";")
            for kv in kvs:
                if "=" in kv:
                    k, v = kv.strip().split("=", 1)
                    params[k.strip()] = v.strip()
        elif low.startswith("# includes:"):
            rest = line.split(":", 1)[1].strip()
            if rest:
                for part in rest.split(","):
                    includes.append(part.strip())
        elif low.startswith("# placeholders:"):
            rest = line.split(":", 1)[1].strip()
            if rest:
                for part in rest.split(","):
                    placeholders.append(part.strip())
    return params, includes, placeholders, idx


def _resolve_include(path: str, base_dir: str) -> str:
    inc_path = path
    if not os.path.isabs(inc_path):
        inc_path = os.path.join(PROMPTS_ROOT, inc_path)
    if not os.path.exists(inc_path):
        # also try relative to base file directory
        inc_path = os.path.join(base_dir, path)
    return _read_file(inc_path)


def _expand_includes(raw_text: str, base_file: str) -> Tuple[str, List[str]]:
    """Process '#include path' lines and return expanded text and list of included files."""
    lines = raw_text.splitlines()
    expanded: List[str] = []
    files: List[str] = [base_file]
    base_dir = os.path.dirname(base_file)
    for line in lines:
        s = line.strip()
        if s.startswith("#include "):
            inc = s[len("#include "):].strip()
            inc_text = _resolve_include(inc, base_dir)
            files.append(os.path.join(PROMPTS_ROOT, inc) if not os.path.isabs(inc) else inc)
            expanded.append(inc_text)
        else:
            expanded.append(line)
    return "\n".join(expanded), files


def _hash_text(text: str, files: List[str]) -> str:
    h = hashlib.sha256()
    h.update(text.encode("utf-8"))
    for f in sorted(files):
        h.update(f.encode("utf-8"))
    return h.hexdigest()[:16]


def _sanitize_braces_for_langchain(text: str) -> str:
    """Escape single braces to avoid ChatPromptTemplate treating JSON keys as variables.

    This doubles all '{' and '}' so they render literally in prompts.
    Note: We do not attempt selective whitelisting here because system prompts
    should not contain runtime variables like {chunk}/{context}; those belong in
    the user message templates managed in code.
    """
    return text.replace("{", "{{").replace("}", "}}")


def load_prompt(name: str, *, lang: str = "de", variant: Optional[str] = None) -> Optional[PromptBundle]:
    """Load a prompt bundle by logical name.

    name: logical agent or judge name, e.g., 'constitution_eu_verifier', 'explainer'
    variant: e.g., 'evidence_only' for explainer
    """
    filename = name
    if variant:
        filename = f"{name}_{variant}"
    path = os.path.join(PROMPTS_ROOT, lang, f"{filename}.txt")
    if not os.path.exists(path):
        return None
    raw = _read_file(path)
    lines = raw.splitlines()
    params, header_includes, placeholders, body_start = _parse_header(lines)
    raw_body = "\n".join(lines[body_start:])
    # Inline #include support in body
    expanded_text, files = _expand_includes(raw_body, path)
    # Prepend system includes from header
    if header_includes:
        header_expanded = []
        for inc in header_includes:
            header_expanded.append(_resolve_include(inc, os.path.dirname(path)))
            files.append(os.path.join(PROMPTS_ROOT, inc) if not os.path.isabs(inc) else inc)
        expanded_text = "\n".join(header_expanded + [expanded_text])
    # Prevent LangChain from interpreting JSON keys as variables
    expanded_text = _sanitize_braces_for_langchain(expanded_text)

    # Optionally prepend a strict agent contract to enforce JSON schema output
    try:
        if str(os.getenv("STRICT_AGENT_CONTRACT", "0")) == "1":
            contract = (
                "SYSTEM CONTRACT: Antworte ausschliesslich mit einem einzigen JSON-Objekt, ohne Erklaertext.\n"
                "Das JSON MUSS folgende Felder enthalten: \n"
                "- issue: string\n- confidence: number (0..1)\n- citations: array[string] (mind. 1 Pinpoint)\n"
                "- doctrine: array[string]\n- hierarchy: string\n- timeframe: string\n- remedy: string\n"
                "- citation_doc_ids: array[string] (nur aus bereitgestellten retrieval.doc_id Werten)\n"
                "Zusaetzliche, nicht spezifizierte Felder sind nicht erlaubt. Bei Unsicherheit: leere Strings/Arrays setzen.\n"
            )
            expanded_text = contract + "\n\n" + expanded_text
    except Exception:
        pass
    phash = _hash_text(expanded_text, files)
    return PromptBundle(
        text=expanded_text,
        params=params,
        includes=header_includes,
        placeholders=placeholders,
        files=files,
        prompt_hash=phash,
    )


def get_prompt_info(name: str, *, lang: str = "de", variant: Optional[str] = None) -> Dict[str, str]:
    b = load_prompt(name, lang=lang, variant=variant)
    if not b:
        return {}
    return {
        "prompt_hash": b.hash,
        "prompt_files": ",".join(b.files),
        "mode": b.params.get("mode", ""),
        "temperature": b.params.get("temperature", ""),
        "top_p": b.params.get("top_p", ""),
        "max_tokens": b.params.get("max_tokens", ""),
    }



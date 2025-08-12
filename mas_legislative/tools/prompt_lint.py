import os
import re
import sys
from typing import List

PROMPTS_ROOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), "prompts")

FORBIDDEN = ["sk-", "api_key", "OPENAI_API_KEY"]
REQUIRED_PLACEHOLDERS = ["{{as_of_date}}"]


def find_prompt_files(root: str) -> List[str]:
    files = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            if fn.endswith(".txt"):
                files.append(os.path.join(dirpath, fn))
    return files


def lint_file(path: str) -> List[str]:
    errors: List[str] = []
    text = open(path, "r", encoding="utf-8").read()
    # forbidden tokens
    for token in FORBIDDEN:
        if token in text:
            errors.append(f"{path}: forbidden token '{token}' found")
    # header must contain params/includes/placeholders lines (optional but recommended)
    header_ok = any(line.lower().startswith("# params:") for line in text.splitlines()[:10])
    if not header_ok:
        errors.append(f"{path}: missing '# params:' header")
    # required placeholders (at least listed in header or used in body)
    for ph in REQUIRED_PLACEHOLDERS:
        if ph not in text:
            errors.append(f"{path}: missing required placeholder {ph}")
    # evidence-only variant check
    if path.endswith("explainer_evidence_only.txt"):
        if "citation_id" not in text:
            errors.append(f"{path}: evidence-only prompt must mention 'citation_id'")
    return errors


def main() -> int:
    root = PROMPTS_ROOT
    if not os.path.exists(root):
        print("No prompts directory found; nothing to lint.")
        return 0
    files = find_prompt_files(root)
    all_errors: List[str] = []
    for f in files:
        all_errors.extend(lint_file(f))
    if all_errors:
        print("Prompt lint errors:")
        for e in all_errors:
            print(" -", e)
        return 1
    print("All prompts passed lint.")
    return 0


if __name__ == "__main__":
    sys.exit(main())



import csv
import json
import os
from typing import Dict, List, Tuple


CSV_PATH = os.getenv("RFI_CSV_PATH", os.path.join(os.path.dirname(os.path.dirname(__file__)), "reports", "eval_results_RFI.csv"))


def _parse_row(row: Dict[str, str]) -> Dict[str, float]:
    def _f(k: str) -> float:
        try:
            return float(row.get(k, "0") or 0)
        except Exception:
            return 0.0
    return {
        "RFI": _f("rfi"),
        "PAC": _f("pac"),
        "HMQ": _f("hmq"),
        "LMR": _f("lmr"),
        "CRR": _f("crr"),
        "DEA": _f("dea"),
        "TAS": _f("tas"),
        "HY": _f("hy"),
    }


def _read_csv() -> List[Dict[str, str]]:
    if not os.path.exists(CSV_PATH):
        return []
    out: List[Dict[str, str]] = []
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        header: List[str] = []
        for i, row in enumerate(reader):
            if i == 0:
                header = row
                continue
            rec = {header[j]: row[j] for j in range(min(len(header), len(row)))}
            out.append(rec)
    return out


def _group_runs(rows: List[Dict[str, str]]) -> Dict[str, List[Dict[str, str]]]:
    # Group by (pdf_path), latest last (file lists are sorted by append order)
    g: Dict[str, List[Dict[str, str]]] = {}
    for r in rows:
        key = r.get("pdf_path", "")
        g.setdefault(key, []).append(r)
    return g


def compare_latest(pdf_path: str | None = None, k: int = 2) -> Dict[str, Dict[str, float]]:
    rows = _read_csv()
    if not rows:
        return {}
    groups = _group_runs(rows)
    if pdf_path:
        items = groups.get(pdf_path, [])[-k:]
    else:
        # Take the largest group
        largest = max(groups.items(), key=lambda kv: len(kv[1]))[1]
        items = largest[-k:]
    if len(items) < 2:
        return {}
    prev, cur = items[-2], items[-1]
    a, b = _parse_row(prev), _parse_row(cur)
    delta = {k: b.get(k, 0.0) - a.get(k, 0.0) for k in b}
    return {"prev": a, "cur": b, "delta": delta}


def main():
    pdf_path = os.environ.get("COMPARE_PDF_PATH")
    k = int(os.environ.get("COMPARE_WINDOW", "2"))
    res = compare_latest(pdf_path, k)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()



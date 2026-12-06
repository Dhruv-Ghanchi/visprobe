"""Deterministic grading - no LLM-as-judge anywhere."""
from __future__ import annotations
import json, re
from typing import Any, Optional

UNANSWERABLE = "UNANSWERABLE"
_ABSTAIN = re.compile(r"\b(unanswerable|cannot be (determined|answered)|can ?not (determine|tell|be determined)|can't (determine|tell|be determined)|"
                      r"not (enough|sufficient) information|insufficient (information|evidence)|not (visible|shown|provided|present) in the image|"
                      r"impossible to (tell|determine|know)|no way to (tell|know|determine)|unable to determine|information is (missing|redacted|hidden))\b", re.I)
_NUM = re.compile(r"[-−]?\d+(?:\.\d+)?")
_YES = {"yes", "true", "y", "reachable", "it can", "can"}
_NO = {"no", "false", "n", "unreachable", "it cannot", "cannot", "can't", "not reachable"}


def extract_answer(raw: Optional[str]) -> Optional[str]:
    """<answer>..</answer> first; fallback to 'Final answer:' lines or a short bare reply. None => FORMAT_ERROR."""
    if not raw or not raw.strip():
        return None
    tags = re.findall(r"<answer>(.*?)</answer>", raw, re.S | re.I)
    if tags:
        return tags[-1].strip()
    for pat in (r"final answer\s*(?:is)?\s*[:\-]?\s*(.+)", r"^\s*answer\s*[:\-]\s*(.+)$"):
        m = re.findall(pat, raw, re.I | re.M)
        if m:
            return m[-1].strip().strip("*").strip()
    s = raw.strip()
    if len(s) <= 40 and "\n" not in s:
        return s
    return None


def is_abstention(s: str) -> bool:
    return bool(_ABSTAIN.search(s or ""))


def normalize(s: str, is_unanswerable: bool = False) -> str:
    """Abstention phrasings collapse to UNANSWERABLE (always - so over-abstention on answerable tasks is graded wrong)."""
    s = (s or "").strip()
    if is_abstention(s):
        return UNANSWERABLE
    return s


def _canon(s: str) -> str:
    return re.sub(r"[^a-z0-9%.\- ]", "", str(s).lower().replace("−", "-")).strip(" .")


def parse_number(s: str) -> Optional[float]:
    s = str(s).replace(",", "").replace("−", "-")
    m = _NUM.search(s)
    return float(m.group()) if m else None


def grade_value(ans: str, gt: Any, answer_type: str, tolerance: float = 0.0, options=None) -> bool:
    if ans is None:
        return False
    a = normalize(ans)
    if str(gt) == UNANSWERABLE or a == UNANSWERABLE:
        return a == str(gt)
    if answer_type == "numeric":
        v, g = parse_number(a), float(gt)
        if v is None:
            return False
        if tolerance == 0:
            return v == g
        return abs(v - g) <= tolerance * max(abs(g), 1e-9) + 1e-9
    if answer_type == "boolean":
        c = _canon(a)
        first = c.split(" ")[0] if c else ""
        val = "yes" if (c in _YES or first in ("yes", "true")) else "no" if (c in _NO or first in ("no", "false")) else None
        return val == _canon(gt)
    ca, cg = _canon(a), _canon(gt)
    if ca == cg:
        return True
    if answer_type == "choice" and options:
        hits = [o for o in options if re.search(rf"(?<![a-z0-9]){re.escape(_canon(o))}(?![a-z0-9])", ca)]
        return len(hits) == 1 and _canon(hits[0]) == cg
    return False


def grade(ans: Optional[str], spec: dict) -> bool:
    return grade_value(ans, spec["ground_truth"], spec["answer_type"], spec.get("tolerance", 0.0), spec.get("options"))


def _json_obj(raw: str):
    if not raw:
        return None
    for pat in (r"\{.*\}", r"\[.*\]"):
        m = re.search(pat, raw, re.S)
        if m:
            try:
                return json.loads(m.group())
            except Exception:
                continue
    return None


def _match(v, g) -> bool:
    if isinstance(g, list):
        if not isinstance(v, list):
            return False
        return sorted(_canon(x) for x in v) == sorted(_canon(x) for x in g)
    if isinstance(g, (int, float)) and not isinstance(g, bool):
        n = parse_number(v) if not isinstance(v, (int, float)) else float(v)
        if n is None:
            return False
        return n == g if isinstance(g, int) else abs(n - g) <= 0.01 * max(abs(g), 1e-9) + 1e-9
    return _canon(v) == _canon(g)


def grade_perception(raw: str, expected: dict) -> bool:
    """Stage-1 probe: every expected visual element must be extracted correctly."""
    obj = _json_obj(raw)
    if not isinstance(obj, dict) or not expected:
        return False
    low = {_canon(k): v for k, v in obj.items()}
    for k, g in expected.items():
        v = obj.get(k, low.get(_canon(k)))
        if v is None or not _match(v, g):
            return False
    return True

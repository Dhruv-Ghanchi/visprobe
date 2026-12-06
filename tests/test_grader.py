"""TC-GRD-01..04 + parsing / perception-probe grading."""
import json
from backend.grader import extract_answer, grade_value, normalize, grade_perception, UNANSWERABLE
from backend.diagnostics import attribute_failure, run_probe


def test_grd01_numeric_tolerance():
    for a in ["100", "100.8", "$100.00", "100.5 units"]:
        assert grade_value(a, "100.0", "numeric", 0.01), a
    assert not grade_value("102.5", "100.0", "numeric", 0.01)
    assert grade_value("$1,234.50", "1234.5", "numeric", 0.01) and grade_value("-12.3", "-12.3", "numeric", 0.01)


def test_grd02_integer_count_strictness():
    assert grade_value("4", "4", "numeric", 0.0)
    assert not grade_value("5", "4", "numeric", 0.0) and not grade_value("4.5", "4", "numeric", 0.0)


def test_grd03_abstention_normalization():
    assert normalize("  unanswerable. ", is_unanswerable=True) == UNANSWERABLE
    assert normalize("Cannot be determined from the image", is_unanswerable=True) == UNANSWERABLE
    assert grade_value("Not enough information", UNANSWERABLE, "numeric", 0.01)
    assert not grade_value("UNANSWERABLE", "42", "numeric", 0.01)          # over-abstention is wrong
    assert not grade_value("7", UNANSWERABLE, "numeric", 0.01)             # hallucination is wrong


def test_grd04_attribution_matrix():
    assert attribute_failure(True, False, True) == "PERCEPTION_ERROR"
    assert attribute_failure(True, True, False) == "REASONING_ERROR"
    assert attribute_failure(True, False, False) == "COMPOUND_ERROR"
    assert attribute_failure(False, None, None) == "FORMAT_ERROR"
    assert extract_answer("I looked carefully and there are many details here that I describe without committing to anything in particular.") is None


class FakeClient:   # test-only: returns fixed strings, never reachable from the app
    def __init__(self, s1, s2): self.s1, self.s2 = s1, s2
    def complete(self, model, prompt, image_bytes=None, image_sha=None, kind="main", **_):
        return dict(text=self.s1 if kind == "perception" else self.s2, latency_ms=1, tokens=1, cached=False)


SPEC = dict(ground_truth="145.5", answer_type="numeric", tolerance=0.01, image_sha256="x",
            ground_truth_evidence=dict(perception_prompt="p", reasoning_prompt="r", perception_values={"Q1 Revenue": 266.5, "Q3 Revenue": 412.0}))


def test_grd04_probe_with_scripted_stages():
    good1, bad1 = json.dumps({"Q1 Revenue": 266.5, "Q3 Revenue": 412.0}), json.dumps({"Q1 Revenue": 250, "Q3 Revenue": 412})
    good2, bad2 = "<answer>145.5</answer>", "<answer>160</answer>"
    for s1, s2, cat in [(bad1, good2, "PERCEPTION_ERROR"), (good1, bad2, "REASONING_ERROR"), (bad1, bad2, "COMPOUND_ERROR")]:
        p = run_probe(FakeClient(s1, s2), "m", SPEC, b"")
        assert attribute_failure(True, p["stage1_correct"], p["stage2_correct"]) == cat


def test_extraction_and_choice_bool():
    assert extract_answer("blah\n<answer> Apr </answer>") == "Apr"
    assert extract_answer("Reasoning...\nFinal answer: 42") == "42"
    assert extract_answer("42") == "42"
    assert grade_value("The answer is Apr", "Apr", "choice", options=["Jan", "Apr", "May"])
    assert not grade_value("Apr or May", "Apr", "choice", options=["Jan", "Apr", "May"])
    assert grade_value("Yes, it can reach the dock", "yes", "boolean") and not grade_value("No", "yes", "boolean")


def test_perception_grading_lists_and_tolerance():
    assert grade_perception('{"blue_crates": ["B3","a1"]}', {"blue_crates": ["A1", "B3"]})
    assert not grade_perception('{"blue_crates": ["B3"]}', {"blue_crates": ["A1", "B3"]})
    assert grade_perception('```json\n{"Subtotal": 100.4, "Tax": 7.5}\n```', {"Subtotal": 100.0, "Tax": 7.5})
    assert not grade_perception("no json here", {"x": 1})

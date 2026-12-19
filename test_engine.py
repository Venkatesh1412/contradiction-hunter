import json, pathlib
from engine import compare, evaluate, extract_facts

import pytest
_D = pathlib.Path(__file__).parent / "data"
CASE = json.loads((_D / "sample_case.json").read_text())
CASE2 = json.loads((_D / "sample_case_2.json").read_text())

def keys(tol):
    return {f.key for f in compare(CASE["statements"], tol)[1]}

def test_default_catches_all_planted_with_no_false_flags():
    r = evaluate(compare(CASE["statements"], 5)[1], CASE["ground_truth"])
    assert r["precision"] == 1.0 and r["recall"] == 1.0

def test_decoys_not_flagged():
    k = keys(5)
    assert not {"time:alarm", "time:power_cut", "time:van_left", "count:intruders"} & k

def test_number_words_normalised():
    s = {"id": "S", "witness": "W", "text": "I saw three men."}
    t = {"id": "T", "witness": "V", "text": "I saw 3 men."}
    assert not compare([s, t])[1]

def test_strict_tolerance_creates_false_positives():
    assert "time:alarm" in keys(0)

def test_loose_tolerance_misses_real_gap():
    assert "time:police_arrival" not in keys(30)

def test_explicit_order_extracted():
    f = extract_facts({"id": "S", "witness": "W", "text": "The power cut came after the alarm."})
    assert f[0].value == "alarm<power_cut"

def test_empty_statement_is_safe():
    assert compare([{"id": "S", "witness": "W", "text": ""}, CASE["statements"][0]])[1] == []


def test_second_case_all_planted_caught_no_false_flags():
    r = evaluate(compare(CASE2["statements"], 5)[1], CASE2["ground_truth"])
    assert r["precision"] == 1.0 and r["recall"] == 1.0

def test_second_case_decoys_not_flagged():
    k = {f.key for f in compare(CASE2["statements"], 5)[1]}
    assert not {"time:alarm", "count:crates", "date:incident"} & k

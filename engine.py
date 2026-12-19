"""Contradiction Hunter engine: extract facts from statements, flag inconsistencies.

Deterministic, rule-based and fully explainable. Every flag points back to the
original sentence. A flag is a lead for a human reviewer, never proof.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import combinations

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"], 1)}
NUM_WORDS = {w: i for i, w in enumerate(
    ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
     "ten", "eleven", "twelve"], 1)}

NOUN_GROUPS = {
    "intruders": ["men", "people", "persons", "intruders", "suspects"],
    "crates": ["crates", "boxes", "bags"],
    "shots": ["shots", "gunshots"],
    "vehicles": ["vans", "vehicles", "cars"],
}
NOUN_TO_GROUP = {n: g for g, ns in NOUN_GROUPS.items() for n in ns}
GROUP_LABEL = {"intruders": "number of intruders", "crates": "number of crates",
               "shots": "number of shots", "vehicles": "number of vehicles"}

EVENTS = {
    "power_cut": r"power\s*cut|power (?:went|was) out|lights went out|blackout|power failure",
    "alarm": r"\balarm",
    "shots": r"\bshots?\b|gunshots?",
    "van_left": r"(?:van|vehicle) (?:left|drove (?:away|off)|sped off)|drove (?:away|off)|\bfled\b",
    "police_arrival": r"police (?:arrived|came|reached)|officers arrived",
    "entry": r"broke in|forced (?:the|a) (?:door|gate)|\bentered\b",
}
EVENT_LABEL = {"power_cut": "power cut", "alarm": "alarm", "shots": "shots",
               "van_left": "van leaving", "police_arrival": "police arrival",
               "entry": "entry"}

LOCATIONS = r"gate\s*\d+|loading bay|main office|car park|back lane|side door"
INTRUDER_RE = re.compile(r"\b(men|intruders|suspects|persons)\b", re.I)
INCIDENT_RE = re.compile(r"break-?in|incident|theft|burglary|robbery", re.I)
DATE_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(MONTHS) + r")\b", re.I)
TIME_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", re.I)
TIME24_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b(?!\s*(?:am|pm))", re.I)
QTY_RE = re.compile(
    r"\b(\d+|" + "|".join(NUM_WORDS) + r")\s+(?:[a-z]+\s+)?(" + "|".join(NOUN_TO_GROUP) + r")\b", re.I)
COLOR_RE = re.compile(r"\b(white|black|blue|red|grey|gray|silver|green)\s+(?:van|car|truck|vehicle)\b", re.I)
LOC_RE = re.compile(r"\b(" + LOCATIONS + r")\b", re.I)
SEQ_RE = re.compile(r"\b(after|before)\b", re.I)

SEVERITY_RANK = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}


@dataclass
class Fact:
    stmt_id: str
    witness: str
    key: str
    label: str
    value: object
    display: str
    sentence: str
    span: tuple | None = None
    source: str = "stated"  # "stated" or "derived from times"


@dataclass
class Finding:
    key: str
    label: str
    severity: str
    entries: list = field(default_factory=list)   # one Fact per statement
    pairs: list = field(default_factory=list)     # (stmt_id, stmt_id) that disagree
    note: str = ""


def split_sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def _to_int(tok: str) -> int:
    tok = tok.lower()
    return int(tok) if tok.isdigit() else NUM_WORDS[tok]


def _minutes(h: int, m: int, ampm: str | None) -> int:
    if ampm:
        h = h % 12 + (12 if ampm.lower() == "pm" else 0)
    return h * 60 + m


def _fmt_time(mins: int) -> str:
    h, m = divmod(mins, 60)
    return f"{(h % 12) or 12}:{m:02d} {'am' if h < 12 else 'pm'}"


def find_times(sent: str):
    out = []
    for m in TIME_RE.finditer(sent):
        out.append((_minutes(int(m.group(1)), int(m.group(2) or 0), m.group(3)), m.span()))
    for m in TIME24_RE.finditer(sent):
        out.append((_minutes(int(m.group(1)), int(m.group(2)), None), m.span()))
    return out


def find_events(sent: str):
    found = []
    for name, pat in EVENTS.items():
        m = re.search(pat, sent, re.I)
        if m:
            found.append((name, m.start(), m.end()))
    return sorted(found, key=lambda x: x[1])


def _order_fact(stmt, earlier, later, sentence, span, source):
    x, y = sorted([earlier, later])
    value = f"{x}<{y}" if earlier == x else f"{y}<{x}"
    return Fact(stmt["id"], stmt["witness"], f"order:{x}~{y}",
                f"Order: {EVENT_LABEL[x]} vs {EVENT_LABEL[y]}", value,
                f"{EVENT_LABEL[earlier]} came before {EVENT_LABEL[later]}",
                sentence, span, source)


def extract_facts(stmt: dict, min_gap: int = 2) -> list[Fact]:
    facts: list[Fact] = []
    event_times: dict[str, tuple[int, str]] = {}
    sid, who = stmt["id"], stmt["witness"]

    for sent in split_sentences(stmt["text"]):
        evs = find_events(sent)
        times = find_times(sent)

        if INCIDENT_RE.search(sent):
            for m in DATE_RE.finditer(sent):
                d, mo = int(m.group(1)), MONTHS[m.group(2).lower()]
                facts.append(Fact(sid, who, "date:incident", "Date of incident", (mo, d),
                                  f"{d} {m.group(2).title()}", sent, m.span()))

        for m in QTY_RE.finditer(sent):
            grp = NOUN_TO_GROUP[m.group(2).lower()]
            n = _to_int(m.group(1))
            facts.append(Fact(sid, who, f"count:{grp}", GROUP_LABEL[grp].capitalize(), n,
                              f"{n} {m.group(2).lower()}", sent, m.span()))

        for m in COLOR_RE.finditer(sent):
            c = m.group(1).lower().replace("gray", "grey")
            facts.append(Fact(sid, who, "attr:van_color", "Colour of vehicle", c, c, sent, m.span()))

        subject = "intruders" if INTRUDER_RE.search(sent) else (evs[0][0] if evs else None)
        for m in LOC_RE.finditer(sent):
            if subject:
                v = re.sub(r"\s+", " ", m.group(1).lower())
                what = "intruders seen" if subject == "intruders" else EVENT_LABEL[subject]
                facts.append(Fact(sid, who, f"loc:{subject}", f"Location: {what}", v,
                                  v.title(), sent, m.span()))

        sm = SEQ_RE.search(sent)
        if len(evs) >= 2 and sm:
            before_ev = [e for e in evs if e[2] <= sm.start()]
            after_ev = [e for e in evs if e[1] >= sm.end()]
            if before_ev and after_ev:
                a, b = before_ev[-1][0], after_ev[0][0]
                if a != b:
                    earlier, later = (a, b) if sm.group(1).lower() == "before" else (b, a)
                    facts.append(_order_fact(stmt, earlier, later, sent, (0, len(sent)), "stated"))
        elif len(evs) == 1 and len(times) == 1:
            ev, (mins, span) = evs[0][0], times[0]
            facts.append(Fact(sid, who, f"time:{ev}", f"Time of {EVENT_LABEL[ev]}", mins,
                              _fmt_time(mins), sent, span))
            event_times.setdefault(ev, (mins, sent))

    for (a, (ta, sa)), (b, (tb, sb)) in combinations(event_times.items(), 2):
        if abs(ta - tb) >= min_gap:
            e, l = (a, b) if ta < tb else (b, a)
            facts.append(_order_fact(stmt, e, l, f"{sa} … {sb}", None, "derived from times"))
    return facts


def _distance(a: Fact, b: Fact) -> int:
    if a.key.startswith("time:"):
        return abs(a.value - b.value)
    return 0 if a.value == b.value else 1


def _severity(key: str, dist: int) -> str:
    if key.startswith("time:"):
        return "LOW" if dist <= 20 else "MEDIUM" if dist <= 60 else "HIGH"
    return "HIGH"


def _note(key: str, dist: int) -> str:
    if key.startswith("time:"):
        return f"Largest gap between accounts: {dist} minutes."
    if key.startswith("order:"):
        return "Accounts disagree on which event happened first."
    return "Accounts give different values for the same detail."


def compare(statements: list[dict], tolerance: int = 5):
    """Return (facts, findings). Times within `tolerance` minutes count as consistent."""
    facts = [f for s in statements for f in extract_facts(s)]
    by_key: dict[str, dict[str, list[Fact]]] = defaultdict(lambda: defaultdict(list))
    for f in facts:
        by_key[f.key][f.stmt_id].append(f)

    findings = []
    for key, per in by_key.items():
        pairs, chosen, worst, worst_dist = [], {}, "LOW", 0
        for (sa, la), (sb, lb) in combinations(per.items(), 2):
            best = min(((_distance(x, y), x, y) for x in la for y in lb), key=lambda t: t[0])
            dist, x, y = best
            limit = tolerance if key.startswith("time:") else 0
            if dist <= limit:
                continue
            pairs.append((sa, sb))
            chosen.setdefault(sa, x)
            chosen.setdefault(sb, y)
            sev = _severity(key, dist)
            if SEVERITY_RANK[sev] > SEVERITY_RANK[worst]:
                worst = sev
            worst_dist = max(worst_dist, dist)
        if not pairs:
            continue
        entries = [chosen.get(sid, lst[0]) for sid, lst in per.items()]
        first = entries[0]
        findings.append(Finding(key, first.label, worst, entries, pairs, _note(key, worst_dist)))
    findings.sort(key=lambda f: (-SEVERITY_RANK[f.severity], f.key))
    return facts, findings


def evaluate(findings: list[Finding], truth: list[str]) -> dict:
    predicted, actual = {f.key for f in findings}, set(truth)
    tp, fp, fn = predicted & actual, predicted - actual, actual - predicted
    p = len(tp) / len(predicted) if predicted else 1.0
    r = len(tp) / len(actual) if actual else 1.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": p, "recall": r, "f1": f1, "true_pos": sorted(tp),
            "false_pos": sorted(fp), "missed": sorted(fn)}

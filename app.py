"""Contradiction Hunter - Streamlit UI (HackDay 2.0, FOR07)."""
import html
import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from engine import SEVERITY_RANK, compare, evaluate

st.set_page_config(page_title="Contradiction Hunter", page_icon="🔎", layout="wide")

CASES = {}
for _p in sorted((Path(__file__).parent / "data").glob("sample_case*.json")):
    _c = json.loads(_p.read_text())
    CASES[_c["title"]] = _c
SEV_COLOR = {"HIGH": "#c0392b", "MEDIUM": "#d68910", "LOW": "#2e86c1"}

st.title("🔎 Contradiction Hunter")
st.caption("Cross-statement fact checker · HackDay 2.0 · FOR07 · fictional data only")
st.warning(
    "A flag means two accounts differ on a detail and a human should look. "
    "It is **not** proof of lying or wrongdoing: people misremember, estimate and "
    "see events from different places."
)

# ---------- sidebar ----------
with st.sidebar:
    st.header("Settings")
    mode = st.radio("Statements", ["Sample case", "Paste your own"])
    tolerance = st.slider("Time tolerance (minutes)", 0, 60, 5,
                          help="Time differences up to this size are treated as consistent.")
    min_sev = st.selectbox("Show severity", ["LOW", "MEDIUM", "HIGH"],
                           help="Show findings at or above this level.")

if mode == "Sample case":
    CASE = CASES[st.sidebar.selectbox("Case", list(CASES))]
    statements = CASE["statements"]
    truth = CASE["ground_truth"]
    st.subheader(CASE["title"])
else:
    truth = None
    n = st.sidebar.number_input("Number of statements", 2, 6, 3)
    statements = []
    for i in range(int(n)):
        c1, c2 = st.columns([1, 4])
        who = c1.text_input("Witness", f"Witness {i + 1}", key=f"w{i}")
        txt = c2.text_area("Statement", key=f"t{i}", height=110,
                           placeholder="Use plain sentences, e.g. 'The alarm went off at 9:45 pm.'")
        statements.append({"id": f"S{i + 1}", "witness": who, "text": txt})
    st.caption("Tip: one event and one time per sentence works best.")

with st.expander("Read the statements", expanded=(mode != "Sample case")):
    for s in statements:
        st.markdown(f"**{s['id']} · {s['witness']}**")
        st.write(s["text"] or "_(empty)_")

facts, findings = compare([s for s in statements if s["text"].strip()], tolerance)
shown = [f for f in findings if SEVERITY_RANK[f.severity] >= SEVERITY_RANK[min_sev]]


def highlight(fact, bad):
    sent = fact.sentence
    if not fact.span:
        return html.escape(sent)
    a, b = fact.span
    color = SEV_COLOR["HIGH"] if bad else "#27ae60"
    return (html.escape(sent[:a]) +
            f"<mark style='background:{color}22;border-bottom:2px solid {color};padding:0 2px'>"
            f"{html.escape(sent[a:b])}</mark>" + html.escape(sent[b:]))


tab1, tab2, tab3, tab4 = st.tabs(["Findings", "Timeline", "Extracted facts", "Evaluation"])

with tab1:
    c = st.columns(4)
    c[0].metric("Statements", len(statements))
    c[1].metric("Facts extracted", len(facts))
    c[2].metric("Flags", len(shown))
    c[3].metric("High severity", sum(f.severity == "HIGH" for f in shown))
    if not shown:
        st.success("No inconsistencies flagged at these settings.")
    for f in shown:
        involved = {sid for pair in f.pairs for sid in pair}
        with st.expander(f"{f.severity} · {f.label}   ({f.note})", expanded=f.severity == "HIGH"):
            cols = st.columns(len(f.entries))
            for col, e in zip(cols, f.entries):
                bad = e.stmt_id in involved
                col.markdown(
                    f"<div style='border-left:4px solid {SEV_COLOR[f.severity] if bad else '#27ae60'};"
                    f"padding:6px 10px'><b>{html.escape(e.witness)}</b><br>"
                    f"<span style='font-size:1.15em'>{html.escape(e.display)}</span>"
                    f"<br><small>{highlight(e, bad)}</small>"
                    f"{'<br><small><i>' + e.source + '</i></small>' if e.source != 'stated' else ''}"
                    f"</div>", unsafe_allow_html=True)
            names = {e.stmt_id: e.witness.split(" (")[0] for e in f.entries}
            st.caption("Disagreeing pairs: " + "; ".join(f"{names[a]} ↔ {names[b]}" for a, b in f.pairs))
    st.download_button("Download findings (JSON)", json.dumps(
        [{"key": f.key, "label": f.label, "severity": f.severity, "note": f.note,
          "accounts": [{"witness": e.witness, "value": e.display, "excerpt": e.sentence}
                       for e in f.entries]} for f in shown], indent=2),
        "findings.json", "application/json")

with tab2:
    bad = {(sid, f.key) for f in findings if f.key.startswith("time:")
           for pair in f.pairs for sid in pair}
    rows = [{"Witness": x.witness.split(" (")[0], "Event": x.label.replace("Time of ", ""),
             "Time": pd.Timestamp("2000-01-01") + pd.Timedelta(minutes=x.value), "Clock": x.display,
             "Disagrees": "yes" if (x.stmt_id, x.key) in bad else "no"}
            for x in facts if x.key.startswith("time:")]
    if not rows:
        st.info("No timed events found. Add times such as 'The alarm went off at 9:45 pm.'")
    else:
        tl = pd.DataFrame(rows)
        base = alt.Chart(tl).encode(
            x=alt.X("Time:T", title="Clock time", axis=alt.Axis(format="%H:%M")),
            y=alt.Y("Witness:N", title=None))
        pts = base.mark_point(filled=True, size=220, strokeWidth=3).encode(
            color=alt.Color("Event:N"),
            stroke=alt.Stroke("Disagrees:N", scale=alt.Scale(domain=["no", "yes"], range=["#ffffff", "#c0392b"]),
                              legend=alt.Legend(title="Accounts disagree")),
            tooltip=["Witness", "Event", "Clock", "Disagrees"])
        st.altair_chart((base.mark_line(color="#cccccc").encode(detail="Witness:N") + pts).properties(height=220),
                        width="stretch")
        st.caption("Each row is one witness's version of events. Red-outlined dots are times that "
                   "disagree with another witness beyond the tolerance.")

with tab3:
    df = pd.DataFrame([{"Statement": f.stmt_id, "Witness": f.witness, "Fact": f.label,
                        "Value": f.display, "Source": f.source, "Original sentence": f.sentence}
                       for f in facts])
    st.dataframe(df, width="stretch", hide_index=True)

with tab4:
    if truth is None:
        st.info("Evaluation uses the sample case, where the contradictions were planted on purpose.")
    else:
        r = evaluate(findings, truth)
        m = st.columns(3)
        m[0].metric("Precision", f"{r['precision']:.0%}", help="Share of flags that are real planted contradictions")
        m[1].metric("Recall", f"{r['recall']:.0%}", help="Share of planted contradictions that were caught")
        m[2].metric("F1", f"{r['f1']:.0%}")
        st.write(f"**Caught:** {', '.join(r['true_pos']) or 'none'}")
        st.write(f"**False flags:** {', '.join(r['false_pos']) or 'none'}")
        st.write(f"**Missed:** {', '.join(r['missed']) or 'none'}")
        st.markdown("#### Tolerance sweep: the false-positive vs. miss trade-off")
        rows = []
        for t in [0, 2, 5, 10, 20, 30]:
            _, fs = compare(statements, t)
            e = evaluate(fs, truth)
            rows.append({"Tolerance (min)": t, "Precision": e["precision"], "Recall": e["recall"],
                         "False flags": len(e["false_pos"]), "Missed": len(e["missed"])})
        sweep = pd.DataFrame(rows)
        st.dataframe(sweep, hide_index=True, width="stretch")
        st.line_chart(sweep.set_index("Tolerance (min)")[["Precision", "Recall"]])
        st.caption("Too strict (0 min) flags ordinary rounding as contradictions. "
                   "Too loose (30 min) hides a real 25-minute discrepancy.")

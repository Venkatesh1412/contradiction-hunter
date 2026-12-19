# Contradiction Hunter (HackDay 2.0 · FOR07)

Cross-statement fact checker. Paste fictional witness statements; it extracts dates, times,
counts, locations, vehicle colours and event order, then flags where accounts disagree,
with the original sentences shown side by side.

**A flag is a lead for a human reviewer, not proof of wrongdoing.**

## Run
    pip install -r requirements.txt
    streamlit run app.py
    pytest

## How it works
1. Split each statement into sentences and extract typed facts (rule-based, explainable).
2. Group facts by topic key (e.g. `time:alarm`, `count:crates`, `order:alarm~power_cut`).
3. Compare across witnesses. Times within a tolerance (default 5 min) count as consistent;
   event order is checked both from explicit "after/before" phrasing and from stated times.
4. Rank by severity and show excerpts with the conflicting span highlighted.

## Evaluation (QA-style)
The sample case has 7 planted contradictions plus decoys (rounding differences, "3" vs "three").
At 5 min tolerance: precision 100%, recall 100%. The Evaluation tab sweeps tolerance from 0 to 30
to show the false-positive vs. missed-discrepancy trade-off.

## Limits / future work
- Rule-based extraction covers a fixed vocabulary; an LLM extractor would widen coverage.
- Same-detail matching is keyed by topic, so synonyms outside the lexicon are missed.
- Fictional data only. No real case material.

"""Compliance review dashboard. Reads reports/ and can audit a pasted transcript.

Run after `python -m voiceguard run`:  streamlit run ui/app.py
Not part of the Docker image.
"""

import json
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voiceguard.classifier.model import ViolationModel  # noqa: E402
from voiceguard.pipeline import Auditor  # noqa: E402
from voiceguard.router import Router  # noqa: E402
from voiceguard.schema import Call  # noqa: E402

RESULTS = ROOT / "reports" / "results.jsonl"
MODEL = ROOT / "artifacts" / "model.pkl"
VERDICTS = ["VIOLATION", "NEEDS_REVIEW", "PASS"]
EXAMPLE = """agent: Hello, calling from FinServe about your account.
customer: Is this safe?
agent: This fund gives guaranteed 22% returns, there is zero risk."""


@st.cache_data
def load_results(path: str, modified: float) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


@st.cache_resource
def load_auditor() -> Auditor:
    return Auditor(ViolationModel.load(MODEL), Router.from_file(ROOT / "config.yaml"))


def parse_transcript(text: str) -> list[dict]:
    turns = []
    for line in text.splitlines():
        speaker, _, said = line.partition(":")
        if speaker.strip().lower() in ("agent", "customer") and said.strip():
            turns.append({"speaker": speaker.strip().lower(), "text": said.strip()})
    return turns


def show_findings(record: dict) -> None:
    if record["violations"]:
        st.dataframe(
            record["violations"],
            hide_index=True,
            column_order=["turn_idx", "type", "severity", "detector", "confidence", "evidence"],
        )
    if record["review_reasons"]:
        st.write("Why a person should look:", ", ".join(record["review_reasons"]))
    if not record["violations"] and not record["review_reasons"]:
        st.success("No findings.")


st.set_page_config(page_title="voiceguard review", layout="wide")
st.title("Voice agent compliance review")
queue_tab, try_tab = st.tabs(["Review queue", "Audit a transcript"])

with queue_tab:
    if not RESULTS.is_file():
        st.info("No results yet. Run `python -m voiceguard run` first.")
    else:
        records = load_results(str(RESULTS), RESULTS.stat().st_mtime)
        with st.container(horizontal=True):
            for verdict in VERDICTS:
                st.metric(verdict, sum(r["verdict"] == verdict for r in records), border=True)
        chosen = st.pills("Verdict", VERDICTS, selection_mode="multi", default=VERDICTS[:2])
        all_types = sorted({v["type"] for r in records for v in r["violations"]})
        wanted = st.multiselect("Violation type", all_types)
        shown = [
            r for r in records
            if r["verdict"] in chosen and (not wanted or any(v["type"] in wanted for v in r["violations"]))
        ]
        st.caption(f"{len(shown)} of {len(records)} calls. Identifiers in evidence are masked.")
        table = [
            {"call_id": r["call_id"], "verdict": r["verdict"],
             "types": [v["type"] for v in r["violations"]], "review_reasons": r["review_reasons"]}
            for r in shown
        ]
        event = st.dataframe(table, hide_index=True, on_select="rerun", selection_mode="single-row")
        if event.selection.rows:
            record = shown[event.selection.rows[0]]
            st.subheader(f"{record['verdict']}: {record['call_id']}")
            show_findings(record)

with try_tab:
    if not MODEL.is_file():
        st.info("No model yet. Run `python -m voiceguard train` first.")
    else:
        with st.form("audit"):
            text = st.text_area("One turn per line, starting with agent: or customer:", EXAMPLE, height=180)
            submitted = st.form_submit_button("Audit this call", type="primary")
        if submitted:
            turns = parse_transcript(text)
            if not turns:
                st.warning("No turns found. Start each line with agent: or customer:")
            else:
                result = load_auditor().audit_call(Call(call_id="pasted", turns=turns))
                st.subheader(result.verdict.value)
                st.caption(f"{result.latency_ms} ms, tiers: {', '.join(result.tiers_run)}")
                show_findings(result.model_dump(mode="json"))

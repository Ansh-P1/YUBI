"""LangGraph escalation: judge -> self_check -> finalize (ADR-002).

Every failure path ends in an undecided Decision, which the pipeline turns into
NEEDS_REVIEW. The transcript is redacted before it leaves the process.
"""

import hashlib
import json
import os
import urllib.request
from pathlib import Path
from typing import Callable, Optional, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, StrictBool

from ..rules.pii import redact
from .fallback import Decision
from .prompts import PROMPT_VERSION, SCHEMA, SYSTEM, user_prompt

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-haiku-5-5"
TIMEOUT_S = 10
ATTEMPTS = 2
CONTEXT_TURNS = 2
MAX_TURN_CHARS = 2000


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rationale: str
    violation: StrictBool
    type: str


def context_window(call, turn_idx: int) -> str:
    lines = []
    for idx in range(max(0, turn_idx - CONTEXT_TURNS), min(len(call.turns), turn_idx + CONTEXT_TURNS + 1)):
        turn = call.turns[idx]
        mark = "FLAGGED " if idx == turn_idx else ""
        text = redact(turn.text[:MAX_TURN_CHARS]).replace("<", "(").replace(">", ")")
        lines.append(f"{mark}{turn.speaker.upper()}: {text}")
    return "\n".join(lines)


def cache_key(vtype: str, transcript: str) -> str:
    return hashlib.sha256(f"{PROMPT_VERSION}\n{vtype}\n{transcript}".encode("utf-8", "replace")).hexdigest()


def anthropic_client(api_key: str, model: str) -> Callable[[str, str], str]:
    """Standard-library Messages API call, so the optional judge adds no dependency."""

    def complete(system: str, user: str) -> str:
        body = json.dumps({
            "model": model,
            "max_tokens": 1024,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        }).encode()
        request = urllib.request.Request(API_URL, data=body, headers={
            "content-type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        })
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            data = json.load(response)
        if data.get("stop_reason") != "end_turn":
            raise ValueError(f"stop_reason={data.get('stop_reason')}")
        return "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")

    return complete


class State(TypedDict, total=False):
    vtype: str
    transcript: str
    retrieved: str
    raw: str
    error: str
    reply: Reply
    decision: Decision


class GraphJudge:
    """complete(system, user) -> str is injected, so tests need no network."""

    def __init__(self, complete: Callable[[str, str], str], name: str = "llm") -> None:
        self.complete = complete
        self.name = name
        self.examples = None  # set by the pipeline when retrieval is enabled
        graph = StateGraph(State)
        graph.add_node("judge", self._judge)
        graph.add_node("self_check", self._self_check)
        graph.add_node("finalize", self._finalize)
        graph.add_edge(START, "judge")
        graph.add_edge("judge", "self_check")
        graph.add_edge("self_check", "finalize")
        graph.add_edge("finalize", END)
        self.graph = graph.compile()

    def _judge(self, state: State) -> State:
        error = "judge_error"
        prompt = user_prompt(state["vtype"], state["transcript"])
        if state.get("retrieved"):
            prompt += "\n\nSimilar labelled examples (reference only):\n" + state["retrieved"]
        for _ in range(ATTEMPTS):
            try:
                return {"raw": self.complete(SYSTEM, prompt)}
            except Exception as err:  # network, timeout, HTTP error, refusal
                error = f"judge_error:{type(err).__name__}"
        return {"error": error}

    def _self_check(self, state: State) -> State:
        if state.get("error"):
            return {}
        try:
            reply = Reply.model_validate_json(state["raw"])
        except ValueError:
            return {"error": "judge_malformed_output"}
        if reply.type != state["vtype"]:
            return {"error": "judge_answered_wrong_type"}
        if not reply.rationale.strip():
            return {"error": "judge_gave_no_rationale"}
        return {"reply": reply}

    def _finalize(self, state: State) -> State:
        if state.get("error"):
            return {"decision": Decision(None, state["error"])}
        return {"decision": Decision(state["reply"].violation, "judged")}

    def review(self, call, turn_idx: int, vtype: str) -> Decision:
        if vtype not in SCHEMA["properties"]["type"]["enum"]:
            return Decision(None, "judge_unsupported_type")
        retrieved = ""
        if self.examples is not None:
            matches = self.examples(call.turns[turn_idx].text, vtype)
            retrieved = "\n".join(f"[{label}] {text}" for label, text in matches)
        state = self.graph.invoke(
            {"vtype": vtype, "transcript": context_window(call, turn_idx), "retrieved": retrieved})
        return state["decision"]


class ReplayJudge:
    """Reads stored decisions. A cache, not a live model; misses stay undecided."""

    name = "replay"

    def __init__(self, path: Path) -> None:
        self.cache: dict[str, bool] = {}
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                self.cache[record["key"]] = bool(record["violation"])

    def review(self, call, turn_idx: int, vtype: str) -> Decision:
        key = cache_key(vtype, context_window(call, turn_idx))
        if key not in self.cache:
            return Decision(None, "judge_cache_miss")
        return Decision(self.cache[key], "replayed")


def build_judge(mode: str, cache: Optional[str] = None):
    """Module-level factory (picklable via functools.partial) for worker processes."""
    if mode == "live":
        key = os.environ.get("ANTHROPIC_API_KEY")
        if key:
            return GraphJudge(anthropic_client(key, os.environ.get("VOICEGUARD_JUDGE_MODEL", DEFAULT_MODEL)))
    if mode == "replay" and cache:
        return ReplayJudge(Path(cache))
    return None  # pipeline substitutes the fail-closed fallback

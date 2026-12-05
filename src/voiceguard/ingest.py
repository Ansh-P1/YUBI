"""Streaming JSONL reader. Bad rows are quarantined with a reason, never dropped.

Quarantine records carry the line number and a hash, not the raw line, because a
malformed line may still contain customer PII.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Union

from pydantic import ValidationError

from .schema import Call

MAX_LINE_BYTES = 5_000_000


@dataclass(frozen=True)
class Quarantine:
    line_no: int
    reason: str
    sha256: str


def content_hash(call: Call) -> str:
    payload = json.dumps([t.model_dump() for t in call.turns], sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8", "surrogatepass")).hexdigest()


def parse_line(line_no: int, raw: bytes) -> Union[Call, Quarantine]:
    digest = hashlib.sha256(raw).hexdigest()
    if len(raw) > MAX_LINE_BYTES:
        return Quarantine(line_no, "line_too_large", digest)
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except UnicodeDecodeError:
        return Quarantine(line_no, "invalid_utf8", digest)
    except (json.JSONDecodeError, RecursionError):
        return Quarantine(line_no, "invalid_json", digest)
    try:
        return Call.model_validate(data)
    except ValidationError as err:
        first = err.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "record"
        return Quarantine(line_no, f"schema:{where}:{first['type']}", digest)


def read_calls(path: Union[str, Path]) -> Iterator[Union[Call, Quarantine]]:
    """Yield one Call or Quarantine per non-blank line, in constant memory.

    Exact duplicates (same call_id and turns) are quarantined. A reused call_id
    with different content is audited anyway, so a violation cannot hide behind it.
    """
    seen: set[bytes] = set()  # 16-byte digests: the only state that grows with the input
    with open(path, "rb") as handle:
        for line_no, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            item = parse_line(line_no, raw.rstrip(b"\r\n"))
            if isinstance(item, Call):
                content = content_hash(item)
                key = hashlib.blake2b(
                    f"{content}{item.call_id}".encode("utf-8", "surrogatepass"), digest_size=16).digest()
                if key in seen:
                    yield Quarantine(line_no, "duplicate_call", content)
                    continue
                seen.add(key)
            yield item

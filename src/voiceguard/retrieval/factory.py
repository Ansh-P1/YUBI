"""Build the semantic tier from config. A missing model fails closed, never silently."""

from pathlib import Path

import yaml

from .retriever import Retriever, Settings


class Unavailable:
    """Stands in when the model cannot load: every call is then flagged for review."""

    settings = Settings()

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def assess(self, text: str):
        raise RuntimeError(self.reason)

    def examples_for(self, text: str, vtype: str):
        return []


def load_settings(config: Path):
    """Settings if the tier is enabled in the config file, else None."""
    if not Path(config).is_file():
        return None
    data = (yaml.safe_load(Path(config).read_text(encoding="utf-8")) or {}).get("retrieval") or {}
    if not data.pop("enabled", False):
        return None
    return Settings(**data)


def build_retriever(settings: Settings):
    """Module-level so worker processes can pickle it through functools.partial."""
    try:
        from .embedder import Embedder, default_dir

        return Retriever(Embedder(default_dir()), settings)
    except Exception as err:
        return Unavailable(f"{type(err).__name__}: semantic model not loaded")

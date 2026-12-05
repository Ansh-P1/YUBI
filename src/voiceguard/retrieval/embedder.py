"""Multilingual sentence embeddings with ONNX Runtime, from pinned and verified files."""

import hashlib
import os
import urllib.request
from pathlib import Path

import numpy as np

REPO = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"  # Apache-2.0
REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
FILES = {  # local name: (path in the repository, sha256)
    "model.onnx": ("onnx/model_quint8_avx2.onnx",
                   "98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f"),
    "tokenizer.json": ("tokenizer.json",
                       "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8"),
}
MAX_TOKENS = 128
BATCH = 32


def default_dir() -> Path:
    return Path(os.environ.get("VOICEGUARD_EMBEDDER_DIR", "artifacts/embedder"))


def _digest(path: Path) -> str:
    sha = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


def fetch(target: Path) -> None:
    """Download the pinned files and refuse anything whose checksum differs."""
    target.mkdir(parents=True, exist_ok=True)
    for name, (remote, expected) in FILES.items():
        path = target / name
        if not path.is_file():
            urllib.request.urlretrieve(f"https://huggingface.co/{REPO}/resolve/{REVISION}/{remote}", path)
        if _digest(path) != expected:
            path.unlink()
            raise RuntimeError(f"checksum mismatch for {name}")
        print(f"{name}: ok")


class Embedder:
    def __init__(self, directory: Path) -> None:
        # Imported here so the default pipeline runs without these packages loaded.
        import onnxruntime
        from tokenizers import Tokenizer

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 1  # parallelism comes from worker processes
        options.inter_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(
            str(Path(directory) / "model.onnx"), options, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.tokenizer = Tokenizer.from_file(str(Path(directory) / "tokenizer.json"))
        self.tokenizer.enable_truncation(MAX_TOKENS)
        self.tokenizer.no_padding()

    def __call__(self, texts: list[str]) -> np.ndarray:
        """Unit vectors. Texts are run one at a time so a result never depends on its batch."""
        out = []
        for encoded in self.tokenizer.encode_batch(texts):
            ids = np.array([encoded.ids], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": np.ones_like(ids),
                    "token_type_ids": np.zeros_like(ids)}
            hidden = self.session.run(None, {k: v for k, v in feed.items() if k in self.inputs})[0]
            vector = hidden[0].mean(axis=0)
            out.append(vector / np.linalg.norm(vector))
        return np.array(out)

"""Disable unused Chroma default embeddings before importing its native engine.

Chroma 0.5 calls DefaultEmbeddingFunction at import time, initializing ONNX
Runtime and its native Microsoft telemetry even when user embeddings are supplied.
This experiment never needs that model. Returning None removes that execution
path; collections explicitly receive vectors from the budgeted provider.
"""
import ast
import difflib
import importlib.util
import importlib.abc
import sys
from pathlib import Path

from .common import ROOT


def configure():
    if "onnxruntime" in sys.modules:
        raise RuntimeError("Use a fresh process: unused ONNX runtime was already imported")
    class NoUnusedOnnx(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname == "onnxruntime" or fullname.startswith("onnxruntime."):
                raise RuntimeError("Unused ONNX initialization is disabled for this experiment")
    if not any(type(f).__name__ == "NoUnusedOnnx" for f in sys.meta_path):
        sys.meta_path.insert(0, NoUnusedOnnx())
    spec = importlib.util.find_spec("chromadb")
    if spec is None:
        raise RuntimeError("Install the upstream requirements first")
    target = Path(spec.origin).parent / "utils/embedding_functions/__init__.py"
    original = target.read_text(encoding="utf-8")
    marker = "# Trading Lab: supplied vectors only; do not initialize ONNX/telemetry."
    if marker in original:
        return
    tree = ast.parse(original)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "DefaultEmbeddingFunction")
    lines = original.splitlines(True)
    modified = "".join(lines[:node.lineno - 1]) + (
        "def DefaultEmbeddingFunction():\n    " + marker + "\n    return None\n") + "".join(lines[node.end_lineno:])
    patch = ROOT / "upstream_patches/runtime/chroma_supplied_vectors_only.patch"
    patch.parent.mkdir(parents=True, exist_ok=True)
    patch.write_text("".join(difflib.unified_diff(original.splitlines(True), modified.splitlines(True),
        fromfile="a/chromadb/utils/embedding_functions/__init__.py", tofile="b/chromadb/utils/embedding_functions/__init__.py")), encoding="utf-8")
    target.write_text(modified, encoding="utf-8")


if __name__ == "__main__":
    configure()
    print("Unused Chroma ONNX initialization removed; no native dependency imported.")

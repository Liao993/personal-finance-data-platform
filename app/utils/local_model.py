"""Load a language model from a folder on this computer, always offline.

Used by Upload Expense (unclear statement lines) and AI Chat (which number a
question is about). `get-ai-model` downloads the folders once; nothing here
ever goes online. Only one model stays in memory at a time (3 to 4 GB each),
so ask for it with load() at every use instead of keeping it.
"""
from __future__ import annotations

import gc
import os
import threading
from pathlib import Path


class LocalAIUnavailable(RuntimeError):
    """The model or the library is not installed on this computer."""


_loaded: dict[Path, tuple] = {}
_lock = threading.Lock()


def is_installed(folder: Path) -> bool:
    return (folder / "config.json").exists()


def load(folder: Path) -> tuple:
    """(tokenizer, model) of the folder; the one loaded before is let go."""
    with _lock:
        if folder not in _loaded:
            _loaded.clear()
            gc.collect()
            _loaded[folder] = _read(folder)
        return _loaded[folder]


def _read(folder: Path) -> tuple:
    if not is_installed(folder):
        raise LocalAIUnavailable("The local AI model is not installed.")
    # Set before the import: the library then refuses every download.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    try:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except ImportError as error:
        raise LocalAIUnavailable("The Transformers library is not installed.") from error
    options = {"local_files_only": True, "trust_remote_code": False}
    tokenizer = AutoTokenizer.from_pretrained(folder, **options)
    model = AutoModelForCausalLM.from_pretrained(
        folder, dtype=torch.bfloat16, use_safetensors=True, **options
    )
    return tokenizer, model.eval()

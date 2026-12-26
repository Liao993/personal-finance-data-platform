"""Run a language model from a file on this computer, always offline.

Used by Upload Expense (unclear statement lines) and AI Chat (which number a
question is about, which explanation fits it). `get-ai-model` downloads the files once; the library that
runs them (llama.cpp) only opens a file and has no way to go online.
"""
from __future__ import annotations

import ctypes
import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import numpy as np  # type: ignore

START, END = "<|im_start|>", "<|im_end|>"  # how Qwen models mark a chat message


class LocalAIUnavailable(RuntimeError):
    """The model or the library is not installed on this computer."""


_loaded: dict[Path, "LocalModel"] = {}  # one at most: a model takes about 4 GB of memory
_lock = threading.Lock()  # one question or statement at a time


def model_file(folder: Path) -> Path | None:
    return next(iter(sorted(folder.glob("*.gguf"))), None)


def is_installed(folder: Path) -> bool:
    return model_file(folder) is not None


@contextmanager
def use(folder: Path, context: int) -> Iterator["LocalModel"]:
    """The folder's model, for one question or statement at a time. It stays in
    memory for the next one, until the other model is needed.
    `context` = the most tokens it can hold, prompt and reply together."""
    with _lock:
        if folder not in _loaded:
            for other in list(_loaded):  # first, so there are never two in memory
                _loaded.pop(other).close()
            _loaded[folder] = _read(folder, context)
        yield _loaded[folder]


def _read(folder: Path, context: int) -> "LocalModel":
    file = model_file(folder)
    if file is None:
        raise LocalAIUnavailable("The local AI model is not installed.")
    try:
        from llama_cpp import Llama
    except ImportError as error:
        raise LocalAIUnavailable("The llama.cpp library is not installed.") from error
    cores = os.cpu_count() or 4
    try:
        # Without use_mmap=False the weights are in memory twice: as in the file, and
        # rearranged for this processor.
        return LocalModel(Llama(str(file), n_ctx=context, n_threads=cores, n_threads_batch=cores,
                                use_mmap=False, verbose=False))
    except ValueError as error:  # a damaged or unknown file
        raise LocalAIUnavailable("The local AI model can't be opened.") from error


def message(role: str, content: str) -> str:
    return f"{START}{role}\n{content}{END}\n"


class LocalModel:
    """Only inside `use()`: the model remembers what it read last."""

    def __init__(self, llama):
        self._llama = llama
        self._prompt: list[int] = []  # the fixed prompt it holds

    def close(self) -> None:
        self._llama.close()

    def tokens(self, text: str, marks: bool = True) -> list[int]:
        """`marks=False` for text a person typed: it can't close its own message."""
        return self._llama.tokenize(text.encode(), add_bos=False, special=marks)

    def read(self, tokens: list[int], after: int = 0) -> None:
        """Read tokens, keeping only the first `after` tokens it read before."""
        self._llama.n_tokens = after
        self._llama.eval(tokens)

    def best(self, options: list[int]) -> int:
        """The most likely next token out of the options."""
        scores = self._llama._ctx.get_logits()
        return max(options, key=lambda token: scores[token])

    def reply(self, prompt: str, most: int) -> str:
        """The most likely reply, up to `most` tokens."""
        said = self._llama.create_completion(
            self.tokens(prompt), max_tokens=most, temperature=0.0, repeat_penalty=1.0, stop=[END])
        return said["choices"][0]["text"]

    def read_prompt(self, tokens: list[int], file: Path) -> None:
        """Read a fixed prompt, or take it from `file` when it was read before.
        Only for text without anything of the owner in it: the file stays on disk."""
        if tokens == self._prompt:
            return
        self._prompt = []
        if not self._open_prompt(tokens, file):
            self.read(tokens)
            self._save_prompt(tokens, file)
        self._prompt = tokens

    def _open_prompt(self, tokens: list[int], file: Path) -> bool:
        import llama_cpp
        if not file.exists():
            return False
        found, count = (llama_cpp.llama_token * len(tokens))(), ctypes.c_size_t()
        self._llama._ctx.kv_cache_clear()
        read = llama_cpp.llama_state_seq_load_file(
            self._llama._ctx.ctx, str(file).encode(), 0, found, len(tokens), ctypes.byref(count))
        return bool(read) and list(found[:count.value]) == tokens

    def _save_prompt(self, tokens: list[int], file: Path) -> None:
        """Through a second name, so a stop halfway never leaves half a file."""
        import llama_cpp
        half = file.with_suffix(".half")
        try:
            saved = llama_cpp.llama_state_seq_save_file(
                self._llama._ctx.ctx, str(half).encode(), 0,
                (llama_cpp.llama_token * len(tokens))(*tokens), len(tokens))
            if not saved:
                raise OSError("not written")
            os.replace(half, file)
        except OSError:  # no space: the prompt is read again next time
            half.unlink(missing_ok=True)
            logging.getLogger(__name__).warning("The chat's prompt could not be saved.")


class TextMatcher:
    """A small second model that turns a text into numbers, so texts that mean the
    same are close together. Under 0.1 GB, so it stays next to the other model."""

    def __init__(self, folder: Path):
        file = model_file(folder)
        if file is None:
            raise LocalAIUnavailable("The local AI search model is not installed.")
        try:
            from llama_cpp import LLAMA_POOLING_TYPE_CLS, Llama
        except ImportError as error:
            raise LocalAIUnavailable("The llama.cpp library is not installed.") from error
        try:
            self._llama = Llama(str(file), embedding=True, n_ctx=512, verbose=False,
                                pooling_type=LLAMA_POOLING_TYPE_CLS)
        except ValueError as error:
            raise LocalAIUnavailable("The local AI search model can't be opened.") from error
        self._lock = threading.Lock()

    def vectors(self, texts: list[str]) -> np.ndarray:
        """One row of length 1 per text: row @ row is how alike two texts are (1 = same)."""
        rows = []
        with self._lock:
            for text in texts:
                rows.append(self._llama.create_embedding(text[:600])["data"][0]["embedding"])
        found = np.array(rows, dtype=float)
        return found / np.linalg.norm(found, axis=1, keepdims=True)

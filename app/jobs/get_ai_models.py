"""Download the local AI models, once.

Run by `./dev.sh get-ai-model` / `./prod.sh get-ai-model`, never by the app.
This is the only step that uses the internet, and it only downloads: the app
reads the models from disk in offline mode (utils/local_model.py). The exact
versions are pinned and the weights are checked against their SHA-256.
"""
from __future__ import annotations

import hashlib
import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Model:
    use: str
    folder: Path
    repo: str
    revision: str
    size: str
    weights: dict[str, str]  # file -> SHA-256


MODELS = (
    Model("Upload Expense (unclear statement lines)",
          Path(os.environ.get("STATEMENT_AI_MODEL_DIR", "/models/statement-reader")),
          "Qwen/Qwen2.5-1.5B-Instruct-GGUF",  # Apache-2.0
          "91cad51170dc346986eccefdc2dd33a9da36ead9", "2 GB",
          {"qwen2.5-1.5b-instruct-q8_0.gguf":
           "d7efb072e7724d25048a4fda0a3e10b04bdef5d06b1403a1c93bd9f1240a63c8"}),
    # Picked by its score on modules/money_chat/test_questions.yml. Full 16-bit
    # weights: the smaller 8-bit file is quicker to load but answers worse.
    Model("AI Chat (which number a question is about)",
          Path(os.environ.get("CHAT_AI_MODEL_DIR", "/models/question-reader")),
          "ggml-org/Qwen3-1.7B-GGUF",  # Apache-2.0
          "daeb8e2d528a760970442092f6bf1e55c3b659eb", "4 GB",
          {"Qwen3-1.7B-f16.gguf":
           "f116fb8bb3237b7ee6acb2ea5058f4459ec6eb83f9bdbc890035935d45086a72"}),
    # As good as a model ten times its size on modules/money_chat/knowledge_questions.yml,
    # and nine times faster.
    Model("AI Chat (which explanation fits a question)",
          Path(os.environ.get("CHAT_SEARCH_MODEL_DIR", "/models/explanation-finder")),
          "CompendiumLabs/bge-small-en-v1.5-gguf",  # MIT
          "d32f8c040ea3b516330eeb75b72bcc2d3a780ab7", "0.1 GB",
          {"bge-small-en-v1.5-f16.gguf":
           "f0b2fef971e8366438bfd2d9aefea1b0115919389448806d290237f638bae999"}),
)


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def damaged(model: Model) -> list[Path]:
    """The weight files that are missing or not the pinned ones."""
    paths = {model.folder / name: wanted for name, wanted in model.weights.items()}
    return [p for p, wanted in paths.items() if not p.exists() or sha256(p) != wanted]


def install(model: Model) -> bool:
    print(f"{model.use}: {model.repo}")
    if not damaged(model):
        print("  already installed.")
        return True

    from huggingface_hub import snapshot_download

    print(f"  downloading (about {model.size})...")
    snapshot_download(model.repo, revision=model.revision, local_dir=model.folder,
                      allow_patterns=[*model.weights])
    bad = damaged(model)
    for path in bad:
        path.unlink(missing_ok=True)
    if bad:
        print("  the download is damaged and was removed. Run the command again.",
              file=sys.stderr)
        return False
    print("  done. The app uses it offline.")
    return True


def main() -> int:
    return 0 if all([install(model) for model in MODELS]) else 1


if __name__ == "__main__":
    sys.exit(main())

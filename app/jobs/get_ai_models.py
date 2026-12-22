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

FILES = ["config.json", "generation_config.json", "tokenizer.json", "tokenizer_config.json",
         "LICENSE", "*.safetensors.index.json"]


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
          "Qwen/Qwen2.5-1.5B-Instruct",  # Apache-2.0
          "989aa7980e4cf806f80c7fef2b1adb7bc71aa306", "3 GB",
          {"model.safetensors":
           "dd924a11b4c220f385b51ffa522daea7c9f3d850e31b162bb5661df483c6d3ee"}),
    # Picked by its score on modules/money_chat/test_questions.yml.
    Model("AI Chat (which number a question is about)",
          Path(os.environ.get("CHAT_AI_MODEL_DIR", "/models/question-reader")),
          "Qwen/Qwen3-1.7B",  # Apache-2.0
          "70d244cc86ccca08cf5af4e1e306ecf908b1ad5e", "4 GB",
          {"model-00001-of-00002.safetensors":
           "169ad53ec313c3a34b06c0809216e4fc072cce444a5d4ff2b59690d064130ed5",
           "model-00002-of-00002.safetensors":
           "912becff8d60672aa8628ef08c05898d9adf17c2ad4ae3caf99b065622fdeff9"}),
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
                      allow_patterns=[*FILES, *model.weights])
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

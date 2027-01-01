"""Download the pinned noncommercial research weights to an external directory."""
from pathlib import Path
import sys

from huggingface_hub import hf_hub_download


def download(root):
    if Path(__file__).resolve().parents[2] in [root, *root.parents]:
        raise ValueError("Choose a weights directory outside the Git checkout.")
    for repo, revision, files in [
        ("Aquos06/LayaMacro", "0b783faef9d7ff6df20409d885c12f798a9faf99",
         ["layamacro-laya.pt"]),
        ("convaiinnovations/laya-typed-decisions", "4d97aac55f30519d9a992818523e81cd33eedc94",
         ["config.json", "model.safetensors", "rl_agent_config.json", "encoder/config.json",
          "tokenizer/tokenizer.json", "tokenizer/tokenizer_config.json"]),
        ("google/siglip2-large-patch16-384", "1b426889ea62b5a72bf9839009a1b184bfc9c178",
         ["config.json", "model.safetensors", "preprocessor_config.json"]),
    ]:
        for name in files:
            hf_hub_download(repo, name, revision=revision, local_dir=root / repo)


if __name__ == "__main__":
    download(Path(sys.argv[1]).resolve())

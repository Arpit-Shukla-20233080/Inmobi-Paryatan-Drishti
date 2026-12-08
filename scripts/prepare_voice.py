"""Download only the local speech weights used by the three-language demo."""
from pathlib import Path

from huggingface_hub import snapshot_download


ROOT = Path(__file__).resolve().parents[1] / "storage" / "voice"
VERSIONS = {"eng": "c71de0fe7204c83f1c10820a7d696d0b450048ba",
            "hin": "1d83b223ec78e30b944f7d96bd117eb3d7023303",
            "awa": "24a704285298309022861b4a17a66901283aa877"}


if __name__ == "__main__":
    languages = ("eng", "hin", "awa")
    snapshot_download("facebook/mms-1b-all", revision="3d33597edbdaaba14a8e858e2c8caa76e3cec0cd", local_dir=ROOT / "asr",
                      allow_patterns=["*.json", "model.safetensors",
                                      *(f"adapter.{code}.safetensors" for code in languages)])
    for code in languages:
        snapshot_download(f"facebook/mms-tts-{code}", revision=VERSIONS[code], local_dir=ROOT / code,
                          allow_patterns=["*.json", "model.safetensors"])

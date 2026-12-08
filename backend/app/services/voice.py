"""Local MMS speech inference. Raw microphone audio stays in memory."""
from contextlib import contextmanager
from functools import lru_cache
from io import BytesIO
import re
from threading import Lock
import wave

from app.core.config import ROOT
from app.services.job_service import JobError

MODELS = ROOT / "storage" / "voice"
CODES = {"en": "eng", "hi": "hin", "awa": "awa"}
RATE = 16000
MAX_BYTES = 20 * RATE * 2
_lock = Lock()


@contextmanager
def speech_slot():
    if not _lock.acquire(blocking=False):
        raise JobError("VOICE_BUSY", 429, retryable=True)
    try:
        yield
    except (ImportError, OSError) as exc:
        raise JobError("VOICE_MODEL_UNAVAILABLE", 503) from exc
    finally:
        _lock.release()


@lru_cache(maxsize=1)
def recognizer():
    from transformers import Wav2Vec2CTCTokenizer, Wav2Vec2FeatureExtractor, Wav2Vec2ForCTC
    path = MODELS / "asr"
    if not (path / "model.safetensors").is_file():
        raise JobError("VOICE_MODEL_UNAVAILABLE", 503)
    return (Wav2Vec2ForCTC.from_pretrained(path, local_files_only=True).eval(),
            Wav2Vec2CTCTokenizer.from_pretrained(path, local_files_only=True),
            Wav2Vec2FeatureExtractor.from_pretrained(path, local_files_only=True))


def transcribe(pcm, language):
    if len(pcm) > MAX_BYTES or len(pcm) < RATE // 2 or len(pcm) % 2:
        raise JobError("INVALID_VOICE_CLIP", 422)
    with speech_slot():
        import numpy as np
        import torch
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        if np.max(np.abs(samples)) < 0.001:
            raise JobError("NO_SPEECH_DETECTED", 422)
        model, tokenizer, extractor = recognizer()
        code = CODES[language]
        if model.target_lang != code:
            model.load_adapter(code, local_files_only=True)
        tokenizer.set_target_lang(code)
        signal = extractor(samples, sampling_rate=RATE, return_tensors="pt").input_values
        with torch.inference_mode():
            ids = model(signal).logits.argmax(dim=-1)[0]
        transcript = tokenizer.decode(ids).strip()
        if not transcript:
            raise JobError("NO_SPEECH_DETECTED", 422)
        return {"text": transcript}


@lru_cache(maxsize=3)
def speaker(code):
    from transformers import VitsModel, VitsTokenizer
    path = MODELS / code
    if not (path / "model.safetensors").is_file():
        raise JobError("VOICE_MODEL_UNAVAILABLE", 503)
    return (VitsModel.from_pretrained(path, local_files_only=True).eval(),
            VitsTokenizer.from_pretrained(path, local_files_only=True))


def spoken_text(text, language):
    # Character vocabularies omit numerals. Spell digits so identifiers and amounts survive.
    digits, point, rupees, percent = {
        "en": ("zero one two three four five six seven eight nine", "point", "rupees", "percent"),
        "hi": ("शून्य एक दो तीन चार पाँच छह सात आठ नौ", "दशमलव", "रुपये", "प्रतिशत"),
        "awa": ("सुन्ना एक दुइ तीन चार पाँच छः सात आठ नौ", "दसमलव", "रुपया", "प्रतिशत"),
    }[language]
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    text = re.sub(r"(?<=\d)\.(?=\d)", f" {point} ", text)
    text = re.sub(r"\d", lambda match: " " + digits.split()[int(match[0])] + " ", text)
    return " ".join(text.replace("₹", f" {rupees} ").replace("%", f" {percent} ").split())


def synthesize(text, language):
    with speech_slot():
        import torch
        model, tokenizer = speaker(CODES[language])
        tokens = tokenizer(spoken_text(text, language), return_tensors="pt")
        if tokens.input_ids.shape[-1] < 3:
            raise JobError("NO_SPEAKABLE_TEXT", 422)
        if tokens.input_ids.shape[-1] > 1600:
            raise JobError("VOICE_TEXT_TOO_LONG", 422)
        with torch.inference_mode():
            audio = model(**tokens).waveform[0].clamp(-1, 1).mul(32767).short().numpy()
        stream = BytesIO()
        with wave.open(stream, "wb") as wav:
            wav.setparams((1, 2, model.config.sampling_rate, 0, "NONE", ""))
            wav.writeframes(audio.astype("<i2").tobytes())
        return stream.getvalue()

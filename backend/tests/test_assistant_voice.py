from io import BytesIO
import os
import wave

import pytest

from app.services import voice
from app.services.job_service import JobError


def test_audio_bounds_and_silence():
    for payload in [b"", b"x" * 16001, b"x" * (voice.MAX_BYTES + 1)]:
        with pytest.raises(JobError, match="INVALID_VOICE_CLIP"):
            voice.transcribe(payload, "awa")


def test_spoken_amount_preserves_digits():
    assert voice.spoken_text("₹12,045.60", "en") == "rupees one two zero four five point six zero"


@pytest.mark.skipif(os.environ.get("TEST_LOCAL_SPEECH") != "1", reason="requires installed MMS checkpoints")
@pytest.mark.parametrize(("language", "question"), [
    ("en", "How much money was spent"),
    ("hi", "कितना पैसा खर्च हुआ"),
    ("awa", "कितना पइसा खरच भवा"),
])
def test_real_voice_round_trip(language, question):
    import torch
    torch.set_num_threads(3)
    with wave.open(BytesIO(voice.synthesize(question, language))) as recording:
        assert recording.getframerate() == voice.RATE
        pcm = recording.readframes(recording.getnframes())
    transcript = voice.transcribe(pcm, language)["text"]
    print(language, question, "=>", transcript)
    assert transcript.strip()

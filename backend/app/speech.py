"""Server-side speech. Audio is processed in memory and is never retained."""
import asyncio
import io
import os
import threading
from functools import lru_cache

MAX_AUDIO_BYTES = 15 * 1024 * 1024
MAX_AUDIO_SECONDS = 180
_inference_lock = threading.Lock()

@lru_cache(maxsize=1)
def whisper_model():
    from faster_whisper import WhisperModel
    return WhisperModel(os.getenv('WHISPER_MODEL', 'base'), device=os.getenv('WHISPER_DEVICE', 'cpu'), compute_type=os.getenv('WHISPER_COMPUTE_TYPE', 'int8'))

def transcribe_audio(data: bytes) -> dict:
    from faster_whisper.audio import decode_audio
    audio = decode_audio(io.BytesIO(data), sampling_rate=16000)
    if len(audio) > MAX_AUDIO_SECONDS * 16000:
        raise ValueError('Answers must be at most three minutes long.')
    with _inference_lock:
        segments, info = whisper_model().transcribe(audio, vad_filter=True, beam_size=5)
        timestamps = [{'start': s.start, 'end': s.end, 'text': s.text.strip()} for s in segments]
    text = ' '.join(s['text'] for s in timestamps).strip()
    if not text:
        raise ValueError('No speech detected. Please record your answer again.')
    return {'text': text, 'segments': timestamps, 'language': info.language}

async def synthesize_question(text: str) -> bytes:
    import edge_tts
    async def collect():
        chunks = []
        async for chunk in edge_tts.Communicate(text, os.getenv('TTS_VOICE', 'en-US-AriaNeural'), rate='-5%').stream():
            if chunk['type'] == 'audio': chunks.append(chunk['data'])
        if not chunks: raise RuntimeError('No audio returned')
        return b''.join(chunks)
    return await asyncio.wait_for(collect(), timeout=40)

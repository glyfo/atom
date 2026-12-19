"""Isolated CPU worker for local narration and speech recognition."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def generate(models: Path, text: str, output: Path, voice: str, rate: int) -> dict[str, object]:
    import soundfile as sf
    import torch
    from kokoro import KModel, KPipeline

    manifest = json.loads((Path(__file__).resolve().parent / "models.json").read_text(encoding="utf-8"))
    tts = manifest["models"]["tts"]
    voice_info = next((item for item in tts["voices"].values() if item["id"] == voice), None)
    if voice_info is None:
        raise ValueError("Unknown voice. Choose af_heart, ef_dora, or em_alex.")
    model_dir = models / "tts"
    model = KModel(repo_id=tts["id"], config=str(model_dir / "config.json"), model=str(model_dir / "kokoro-v1_0.pth")).to("cpu").eval()
    pipeline = KPipeline(lang_code=voice_info["language"], repo_id=tts["id"], model=model)
    if voice_info["language"] == "a":
        pipeline.g2p.lexicon.golds["atom"] = "ˈætəm"
    chunks = []
    with torch.inference_mode():
        for _, _, audio in pipeline(text, voice=str(model_dir / "voices" / f"{voice}.pt"), speed=rate / 180.0):
            if audio is not None and len(audio):
                chunks.append(audio.detach().cpu())
    if not chunks:
        raise ValueError("Kokoro returned no speech audio")
    waveform = torch.cat(chunks).numpy()
    output.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(output), waveform, 24000, subtype="PCM_16")
    return {"status": "succeeded", "skill": "voice-generate", "output": str(output), "backend": "Kokoro-82M", "voice": voice, "sample_rate_hz": 24000}


def transcribe(models: Path, source: Path, language: str | None) -> dict[str, object]:
    from faster_whisper import WhisperModel

    model_path = models / "transcription"
    model = WhisperModel(str(model_path), device="cpu", compute_type="int8", cpu_threads=4)
    segments, info = model.transcribe(str(source), language=language, vad_filter=True, beam_size=5, word_timestamps=True)
    values = [{"start": float(segment.start), "end": float(segment.end), "text": segment.text.strip(),
               "words": [{"word": word.word.strip(), "start": float(word.start), "end": float(word.end)} for word in (segment.words or []) if word.word.strip()]}
              for segment in segments if segment.text.strip()]
    if not values:
        raise ValueError("No speech was detected in the audio")
    return {"status": "succeeded", "skill": "audio-transcribe", "language": info.language, "language_probability": float(info.language_probability), "segments": values}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("generate", "transcribe"))
    parser.add_argument("--models", type=Path, required=True)
    args = parser.parse_args()
    request = json.load(sys.stdin)
    if args.action == "generate":
        result = generate(args.models, str(request["text"]), Path(request["output"]), str(request["voice"]), int(request["rate"]))
    else:
        result = transcribe(args.models, Path(request["input"]), request.get("language"))
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"voice worker: {error}", file=sys.stderr)
        raise SystemExit(1)

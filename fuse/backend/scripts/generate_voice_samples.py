"""Generate preview clips for every Orpheus preset voice.

Run from the project root:
    .venv\\python.exe backend\\scripts\\generate_voice_samples.py [--force]

Each voice speaks tts_service.SAMPLE_SENTENCE once; the wav is cached in
backend/assets/voice_samples/ and served as the "Play Sample" preview in the
voice picker. Already-generated samples are skipped unless --force is passed.
Add a voice to ORPHEUS_VOICES in config.py and rerun to cover it.
"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows cp1252 console chokes on ✅
sys.path.insert(0, str(Path(__file__).parent.parent))  # make backend/ importable

from config import ORPHEUS_VOICES, GROQ_API_KEY_2
from services import tts_service


def main() -> int:
    if not GROQ_API_KEY_2:
        print("❌ No GROQ_API_KEY_2 / GROQ_API_KEY in .env — cannot call the Orpheus API.")
        return 1

    force = "--force" in sys.argv
    failed = []
    for voice in ORPHEUS_VOICES:
        try:
            path = tts_service.generate_voice_sample(voice, force=force)
            print(f"  {voice:<8} → {path.name}")
        except Exception as e:
            failed.append(voice)
            print(f"  {voice:<8} → FAILED: {e}")

    if failed:
        print(f"\n❌ {len(failed)} sample(s) failed: {failed}")
        return 1
    print(f"\n✅ All {len(ORPHEUS_VOICES)} voice samples ready in assets/voice_samples/")
    return 0


if __name__ == "__main__":
    sys.exit(main())

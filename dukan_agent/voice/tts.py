"""
Text-to-Speech (TTS) module for DukanAgent.
Converts Arabic agent responses to speech using gTTS (Google Text-to-Speech).
Supports all three dialects: Saudi, Egyptian, Emirati.
Audio files are saved to dukan_agent/voice/output/.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from gtts import gTTS
from gtts.tts import gTTSError

# Output directory for generated audio files
_OUTPUT_DIR = Path(__file__).parent / "output"
_OUTPUT_DIR.mkdir(exist_ok=True)

# gTTS language + TLD mapping for dialect-specific voice accents
# gTTS uses TLD to select regional Google TTS voice servers:
#   com.sa → Saudi Arabia accent
#   com.eg → Egyptian accent
#   ae     → UAE accent (closest available)
_DIALECT_CONFIG: dict[str, dict[str, str]] = {
    "saudi": {
        "lang": "ar",
        "tld": "com.sa",
        "label": "السعودية",
    },
    "egyptian": {
        "lang": "ar",
        "tld": "com.eg",
        "label": "مصر",
    },
    "emirati": {
        "lang": "ar",
        "tld": "ae",
        "label": "الإمارات",
    },
}

# Fallback TLD if dialect-specific server fails
_FALLBACK_TLD = "com"


def synthesize(
    text: str,
    dialect: str = "saudi",
    filename: str | None = None,
    slow: bool = False,
) -> dict[str, Any]:
    """
    Convert Arabic text to speech and save as an MP3 file.

    Args:
        text: Arabic text to synthesize.
        dialect: "saudi" | "egyptian" | "emirati" — selects the regional voice.
        filename: Output filename (without extension). Auto-generated if None.
        slow: If True, speaks more slowly (useful for testing).

    Returns:
        Dict with:
            - success: bool
            - file_path: str path to the saved MP3 file (on success)
            - dialect: dialect used
            - tld: gTTS TLD server used
            - error: error message (on failure)
    """
    config = _DIALECT_CONFIG.get(dialect, _DIALECT_CONFIG["saudi"])

    if filename is None:
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"response_{dialect}_{ts}"

    output_path = _OUTPUT_DIR / f"{filename}.mp3"

    # Try dialect-specific TLD first, fall back to generic
    for tld in (config["tld"], _FALLBACK_TLD):
        try:
            tts = gTTS(text=text, lang=config["lang"], tld=tld, slow=slow)
            tts.save(str(output_path))
            return {
                "success": True,
                "file_path": str(output_path),
                "dialect": dialect,
                "label": config["label"],
                "tld": tld,
                "error": None,
            }
        except gTTSError as exc:
            if tld == _FALLBACK_TLD:
                return {
                    "success": False,
                    "file_path": None,
                    "dialect": dialect,
                    "tld": tld,
                    "error": f"gTTS error: {exc}",
                }
            continue  # Try fallback TLD
        except Exception as exc:
            return {
                "success": False,
                "file_path": None,
                "dialect": dialect,
                "tld": tld,
                "error": f"Unexpected error: {exc}",
            }

    return {
        "success": False,
        "file_path": None,
        "dialect": dialect,
        "tld": _FALLBACK_TLD,
        "error": "All TTS servers failed.",
    }


def play(file_path: str) -> bool:
    """
    Attempt to play an MP3 file using available system audio players.

    Tries: mpg321 → mpg123 → aplay (after conversion) → ffplay.
    Returns False if no player is available (file is still saved).

    Args:
        file_path: Path to the MP3 file.

    Returns:
        True if playback succeeded, False otherwise.
    """
    players = [
        ["mpg321", file_path],
        ["mpg123", "-q", file_path],
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", file_path],
    ]

    for cmd in players:
        try:
            result = subprocess.run(
                cmd,
                check=True,
                capture_output=True,
                timeout=60,
            )
            return True
        except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
            continue

    return False


def synthesize_and_play(
    text: str,
    dialect: str = "saudi",
    filename: str | None = None,
) -> dict[str, Any]:
    """
    Synthesize speech and immediately attempt playback.

    Convenience wrapper combining synthesize() + play().

    Args:
        text: Arabic text to speak.
        dialect: "saudi" | "egyptian" | "emirati".
        filename: Optional base filename.

    Returns:
        Result dict from synthesize() with added "played" bool key.
    """
    result = synthesize(text, dialect=dialect, filename=filename)
    played = False
    if result["success"] and result["file_path"]:
        played = play(result["file_path"])
    result["played"] = played
    return result


def get_output_files() -> list[Path]:
    """
    Return all generated MP3 files in the output directory, newest first.

    Returns:
        List of Path objects for existing .mp3 files.
    """
    return sorted(_OUTPUT_DIR.glob("*.mp3"), key=lambda p: p.stat().st_mtime, reverse=True)


def cleanup_old_files(keep: int = 20) -> int:
    """
    Delete old output MP3 files, keeping only the most recent N files.

    Args:
        keep: Number of most-recent files to retain.

    Returns:
        Number of files deleted.
    """
    files = get_output_files()
    to_delete = files[keep:]
    for f in to_delete:
        f.unlink(missing_ok=True)
    return len(to_delete)

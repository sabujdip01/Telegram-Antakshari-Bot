"""
Persistence layer.

- Songs are loaded once from data/songs.json.
- Player stats are stored one JSON file per (chat, user) pair, named
  "<chat_id>_<user_id>.json" inside data/stats/, exactly as requested.
  This keeps the bot dependency-free (no database needed) and makes
  each player's record trivially inspectable / git-diffable.
"""

import json
import logging
from pathlib import Path
from typing import Optional

import config

logger = logging.getLogger(__name__)

_songs_cache: Optional[list] = None


def load_songs() -> list:
    """Load (and cache) the song bank from data/songs.json."""
    global _songs_cache
    if _songs_cache is None:
        with open(config.SONGS_FILE, "r", encoding="utf-8") as f:
            _songs_cache = json.load(f)
        logger.info("Loaded %d songs from %s", len(_songs_cache), config.SONGS_FILE)
    return _songs_cache


def _stats_path(chat_id: int, user_id: int) -> Path:
    return config.STATS_DIR / f"{chat_id}_{user_id}.json"


def get_stats(chat_id: int, user_id: int) -> dict:
    """Return a player's all-time record for a given chat, creating a
    default record in memory (not yet written to disk) if none exists."""
    path = _stats_path(chat_id, user_id)
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "user_id": user_id,
        "name": "",
        "total_points": 0,
        "games_played": 0,
        "wins": 0,
        "correct_answers": 0,
    }


def save_stats(chat_id: int, user_id: int, record: dict) -> None:
    path = _stats_path(chat_id, user_id)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, ensure_ascii=False)


def record_game_result(chat_id: int, user_id: int, name: str, points_earned: int,
                        correct_answers: int, is_winner: bool) -> dict:
    """Update and persist a single player's stats after a game ends."""
    record = get_stats(chat_id, user_id)
    record["user_id"] = user_id
    record["name"] = name
    record["total_points"] = record.get("total_points", 0) + points_earned
    record["games_played"] = record.get("games_played", 0) + 1
    record["correct_answers"] = record.get("correct_answers", 0) + correct_answers
    if is_winner:
        record["wins"] = record.get("wins", 0) + 1
    save_stats(chat_id, user_id, record)
    return record


def get_chat_leaderboard(chat_id: int) -> list:
    """Return all stored records for a chat, sorted by total_points desc."""
    records = []
    prefix = f"{chat_id}_"
    for path in config.STATS_DIR.glob(f"{prefix}*.json"):
        try:
            with open(path, "r", encoding="utf-8") as f:
                records.append(json.load(f))
        except (json.JSONDecodeError, OSError):
            logger.warning("Skipping unreadable stats file: %s", path)
    records.sort(key=lambda r: r.get("total_points", 0), reverse=True)
    return records

"""
Central configuration for the Antakshari Telegram Bot.
Reads the bot token from the BOT_TOKEN environment variable
(see .env.example) so no secret ever needs to be committed to git.
"""

import os
from pathlib import Path

try:
    # Optional: if python-dotenv is installed and a .env file exists,
    # load it automatically. Not a hard requirement.
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent

# --- Secrets / environment ---------------------------------------------
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
BOT_USERNAME_CREDIT = "@sabujdip01"  # credited in footer messages

# --- Data files ----------------------------------------------------------
SONGS_FILE = BASE_DIR / "data" / "songs.json"
STATS_DIR = BASE_DIR / "data" / "stats"
STATS_DIR.mkdir(parents=True, exist_ok=True)

# --- Lobby (/play, /join) timing -----------------------------------------
LOBBY_WAIT_SECONDS = 30      # how long the lobby waits after last join
LOBBY_TICK_SECONDS = 5       # how often the countdown message is edited
MIN_PLAYERS_TO_START = 2     # minimum participants required to start

# --- Question round timing ------------------------------------------------
QUESTION_TIME_SECONDS = 45   # time given per participant per question
QUESTION_TICK_SECONDS = 5    # how often the countdown message is edited

# --- Scoring ---------------------------------------------------------------
POINTS_PER_CORRECT = 5
# Fuzzy-match ratio (0-1) above which an answer counts as
# "correct or partially correct" against the song/movie name.
ANSWER_MATCH_THRESHOLD = 0.6

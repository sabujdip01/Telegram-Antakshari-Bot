# 🎶 Antakshari Bot

A Telegram group game bot where players race to name the movie behind a
Bollywood song line before the clock runs out. Last player standing wins.

Made with ❤️ by [@sabujdip01](https://t.me/sabujdip01)

---

## Features

- **Group-only gameplay** — `/start` in a private chat just shows
  instructions and tells the user to add the bot to a group.
- **Lobby system** — `/play` opens a 30-second join window that resets
  every time someone `/join`s; the live countdown is edited into the
  same message every 5 seconds.
- **Turn-based rounds** — each player gets 45 seconds to answer a song
  question (countdown edited every 5 seconds). A correct/partially
  correct answer scores **+5 points** and passes to the next player; a
  wrong or missed answer eliminates that player.
- **Fuzzy answer checking** — answers are matched against both the
  movie name and the song line using normalization + `difflib`, so
  minor typos or partial answers still count.
- **Persistent per-group stats** — every player's all-time points,
  games played, wins, and correct answers are stored in
  `data/stats/<chat_id>_<user_id>.json` and shown at the end of every
  game and via `/stats`.
- **Native command menu** — typing `/` in a group shows `/start`,
  `/play`, `/join`, `/stats` with one-line descriptions (registered via
  `setMyCommands`).

## Commands

| Command  | Description |
|----------|-------------|
| `/start` | Welcome message and how to play (group + PM instructions) |
| `/play`  | Open a game lobby (the caller is player 1) |
| `/join`  | Join the open lobby |
| `/stats` | Show this group's all-time leaderboard |

## Setup

1. **Get a bot token** from [@BotFather](https://t.me/BotFather) on Telegram.
2. **Install dependencies:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```
3. **Configure your token:**
   ```bash
   cp .env.example .env
   # then edit .env and paste your token into BOT_TOKEN=
   ```
4. **Run the bot:**
   ```bash
   python bot.py
   ```
5. Add the bot to a Telegram group, give it permission to send/edit
   messages, and type `/play` to start.

## Project layout

```
.
├── bot.py            # entry point: builds the Application, registers handlers
├── game.py           # Game state machine: lobby, turns, timers, scoring
├── matching.py        # fuzzy answer-checking logic
├── storage.py         # song bank loading + per-chat/user stats persistence
├── config.py           # tunable constants, reads BOT_TOKEN from env
├── data/
│   ├── songs.json      # song bank (id, song line, movie, singers) — feel free to extend
│   └── stats/           # one <chat_id>_<user_id>.json per player per group (git-ignored)
├── requirements.txt
├── .env.example
└── .gitignore
```

## Game flow in detail

1. **`/play`** — the caller becomes participant #1. A lobby message is
   posted and re-edited every 5 seconds counting down from 30. If
   nobody else joins within 30 seconds, the lobby is cancelled and the
   message is edited to say so.
2. **`/join`** — each join resets the 30-second window (welcoming the
   new player into the same, edited message). Once 30 seconds pass
   with no further joins (and at least 2 players are in), the game
   begins.
3. **Rounds** — players are asked questions in join order. Each
   question message counts down from 45 seconds, edited every 5
   seconds. A correct/partially-correct answer scores +5 and passes
   the turn to the next surviving player. A wrong or missed answer
   eliminates that player and passes to whoever is next in the
   (now-shorter) rotation.
4. **Game over** — once only one player remains, the bot announces the
   winner, a final scoreboard (points + correct-answer counts), and
   each player's updated all-time stats for the group, then persists
   everything to `data/stats/`.
5. **`/stats`** — reads every `<chat_id>_*.json` file for the current
   group and prints a ranked, medal-emoji leaderboard.

## Extending the song bank

`data/songs.json` is a flat array of:

```json
{"id": 1, "song": "Agar Tum Saath Ho", "movie": "Tamasha", "singers": ["Alka Yagnik", "Arijit Singh"]}
```

Just append more objects with unique `id`s — no code changes needed.

## Notes

- Timers are implemented with plain `asyncio` background tasks per
  chat (no external scheduler/database needed), so the bot is safe to
  self-host on a small VPS or free-tier instance.
- Player stats live on disk as JSON, not in a database — simple, and
  easy to inspect/back up, at the cost of not being suited to a
  heavily multi-instance/horizontally-scaled deployment.

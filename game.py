"""
Core game engine for the Antakshari bot.

One Game object lives per active group chat (either in "lobby" or
"running" state) and is fully driven by asyncio background tasks that
edit a single Telegram message every few seconds — no external
scheduler / job-queue dependency required.
"""

import asyncio
import html
import logging
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from telegram import Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import ContextTypes

import config
import storage
from matching import check_answer

logger = logging.getLogger(__name__)


def mention(user_id: int, name: str) -> str:
    """HTML mention link that pings the user without needing @username."""
    return f'<a href="tg://user?id={user_id}">{html.escape(name)}</a>'


def display_name(user) -> str:
    return user.full_name or user.username or f"Player {user.id}"


@dataclass
class Game:
    chat_id: int
    host_id: int
    host_name: str

    state: str = "lobby"  # "lobby" | "running"

    # lobby phase
    players: Dict[int, str] = field(default_factory=dict)   # user_id -> name, join order preserved (py3.7+ dict)
    lobby_msg_id: Optional[int] = None
    lobby_task: Optional[asyncio.Task] = None
    last_joiner: Optional[str] = None  # None == still showing the "started by" header

    # running phase
    alive: List[int] = field(default_factory=list)
    turn_idx: int = 0
    used_song_ids: set = field(default_factory=set)
    current_song: Optional[dict] = None
    question_msg_id: Optional[int] = None
    question_task: Optional[asyncio.Task] = None
    awaiting_answer: bool = False
    scores: Dict[int, int] = field(default_factory=dict)
    correct_counts: Dict[int, int] = field(default_factory=dict)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    final_round: bool = False  # True once only one player remains and
    # they're being given one last confirmation question before winning


class GameManager:
    def __init__(self):
        self.games: Dict[int, Game] = {}
        self.songs = storage.load_songs()

    # ------------------------------------------------------------------ #
    # Commands
    # ------------------------------------------------------------------ #

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat = update.effective_chat
        if chat.type == "private":
            text = (
                "🎶 <b>Welcome to Antakshari Bot!</b>\n\n"
                "I host a fast-paced Bollywood song-guessing game for your "
                "Telegram groups.\n\n"
                "<b>How it works:</b>\n"
                "• Someone starts a game lobby with /play\n"
                "• Others join with /join\n"
                "• I'll fire song lines at each player in turn — guess the "
                "movie before the timer runs out!\n"
                "• Wrong answer or no answer = you're out. Last player "
                "standing wins!\n\n"
                "🚫 Bot can work in group only. Add me into group(s) to play.\n\n"
                f"Made with ❤️ by {config.BOT_USERNAME_CREDIT}"
            )
        else:
            text = (
                "🎶 <b>Antakshari Bot is ready!</b>\n\n"
                "<b>How to play:</b>\n"
                "• Type /play to open a game lobby (you'll be player 1)\n"
                "• Everyone else types /join to hop in\n"
                "• I'll ask each player a song question in turn — answer "
                "before time runs out to score points!\n\n"
                "Ready? Start the game with /play, and tell your friends "
                "to /join.\n\n"
                f"Made with ❤️ by {config.BOT_USERNAME_CREDIT}"
            )
        await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)

    async def cmd_play(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat = update.effective_chat
        user = update.effective_user

        if chat.type == "private":
            await update.effective_message.reply_text(
                "🚫 This bot can work in groups only. Add me into a group to play!"
            )
            return

        chat_id = chat.id
        existing = self.games.get(chat_id)
        if existing:
            if existing.state == "lobby":
                await update.effective_message.reply_text(
                    "A game lobby is already open here — type /join to hop in!"
                )
            else:
                await update.effective_message.reply_text(
                    "A game is already in progress in this chat. Wait for it to finish!"
                )
            return

        name = display_name(user)
        game = Game(chat_id=chat_id, host_id=user.id, host_name=name)
        game.players[user.id] = name
        self.games[chat_id] = game

        msg = await update.effective_message.reply_text(
            self._lobby_text(game, config.LOBBY_WAIT_SECONDS),
            parse_mode=ParseMode.HTML,
        )
        game.lobby_msg_id = msg.message_id
        self._restart_lobby_timer(context, game)

    async def cmd_join(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat = update.effective_chat
        user = update.effective_user

        if chat.type == "private":
            await update.effective_message.reply_text(
                "🚫 This bot can work in groups only. Add me into a group to play!"
            )
            return

        game = self.games.get(chat.id)
        if not game:
            await update.effective_message.reply_text(
                "There's no open game lobby right now. Start one with /play!"
            )
            return
        if game.state != "lobby":
            await update.effective_message.reply_text(
                "A game is already running here — wait for it to finish before joining."
            )
            return
        if user.id in game.players:
            await update.effective_message.reply_text("You're already in the lobby!")
            return

        name = display_name(user)
        game.players[user.id] = name
        game.last_joiner = name

        await self._edit_lobby(context, game, config.LOBBY_WAIT_SECONDS)
        self._restart_lobby_timer(context, game)

    async def cmd_stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat = update.effective_chat
        if chat.type == "private":
            await update.effective_message.reply_text(
                "🚫 Stats are tracked per group. Use /stats inside a group chat!"
            )
            return

        records = storage.get_chat_leaderboard(chat.id)
        if not records:
            await update.effective_message.reply_text(
                "No stats yet for this group — play a game with /play first!"
            )
            return

        medals = ["🥇", "🥈", "🥉"]
        lines = ["🏆 <b>All-Time Leaderboard</b>\n"]
        for i, rec in enumerate(records, start=1):
            prefix = medals[i - 1] if i <= 3 else f"{i}."
            lines.append(
                f"{prefix} {html.escape(rec.get('name', 'Unknown'))} — "
                f"<b>{rec.get('total_points', 0)} pts</b> "
                f"(🎮 {rec.get('games_played', 0)} played, "
                f"🏅 {rec.get('wins', 0)} wins, "
                f"✅ {rec.get('correct_answers', 0)} correct)"
            )
        await update.effective_message.reply_text(
            "\n".join(lines), parse_mode=ParseMode.HTML
        )

    # ------------------------------------------------------------------ #
    # Free-text message handling (answers during a running game)
    # ------------------------------------------------------------------ #

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat = update.effective_chat
        if chat.type == "private":
            return
        game = self.games.get(chat.id)
        if not game or game.state != "running":
            return
        if not game.alive:
            return

        user = update.effective_user
        current_uid = game.alive[game.turn_idx]
        if user.id != current_uid:
            return  # not this player's turn

        if not await self._try_claim_answer(game):
            return  # timer already fired / answer already claimed

        if game.question_task and not game.question_task.done():
            game.question_task.cancel()

        text = update.effective_message.text or ""
        correct = check_answer(text, game.current_song)
        if correct:
            await self._on_correct_answer(context, game)
        else:
            await self._on_wrong_or_timeout(context, game, reason="wrong")

    # ------------------------------------------------------------------ #
    # Lobby internals
    # ------------------------------------------------------------------ #

    def _lobby_text(self, game: Game, remaining: int) -> str:
        names = ", ".join(html.escape(n) for n in game.players.values())
        if game.last_joiner is None:
            header = f"🎮 <b>Game lobby started by {html.escape(game.host_name)}!</b>"
            footer = f"Type /join to join the game.\nTime left: <b>{remaining}</b> seconds"
        else:
            header = f"✅ <b>{html.escape(game.last_joiner)} joined the lobby. Welcome to the game!</b>"
            footer = (
                f"Type /join to join too.\n"
                f"Wait for next <b>{remaining}</b> seconds for other participants."
            )
        return f"{header}\nPlayers ({len(game.players)}): {names}\n\n{footer}"

    def _termination_text(self) -> str:
        return (
            "❌ Game could not be started as no other participant(s) joined in "
            "30 seconds.\nStart the game with /play command"
        )

    async def _edit_lobby(self, context: ContextTypes.DEFAULT_TYPE, game: Game, remaining: int):
        try:
            await context.bot.edit_message_text(
                chat_id=game.chat_id,
                message_id=game.lobby_msg_id,
                text=self._lobby_text(game, remaining),
                parse_mode=ParseMode.HTML,
            )
        except BadRequest as e:
            if "not modified" not in str(e).lower():
                logger.warning("Failed to edit lobby message: %s", e)

    def _restart_lobby_timer(self, context: ContextTypes.DEFAULT_TYPE, game: Game):
        if game.lobby_task and not game.lobby_task.done():
            game.lobby_task.cancel()
        game.lobby_task = asyncio.create_task(self._run_lobby_timer(context, game.chat_id))

    async def _run_lobby_timer(self, context: ContextTypes.DEFAULT_TYPE, chat_id: int):
        try:
            remaining = config.LOBBY_WAIT_SECONDS
            while remaining > config.LOBBY_TICK_SECONDS:
                await asyncio.sleep(config.LOBBY_TICK_SECONDS)
                game = self.games.get(chat_id)
                if not game or game.state != "lobby":
                    return
                remaining -= config.LOBBY_TICK_SECONDS
                await self._edit_lobby(context, game, remaining)

            await asyncio.sleep(config.LOBBY_TICK_SECONDS)
            game = self.games.get(chat_id)
            if not game or game.state != "lobby":
                return

            if len(game.players) >= config.MIN_PLAYERS_TO_START:
                await self._begin_game(context, game)
            else:
                try:
                    await context.bot.edit_message_text(
                        chat_id=game.chat_id,
                        message_id=game.lobby_msg_id,
                        text=self._termination_text(),
                    )
                except BadRequest:
                    pass
                del self.games[chat_id]
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("Lobby timer crashed for chat %s", chat_id)

    # ------------------------------------------------------------------ #
    # Running-game internals
    # ------------------------------------------------------------------ #

    async def _begin_game(self, context: ContextTypes.DEFAULT_TYPE, game: Game):
        game.state = "running"
        game.alive = list(game.players.keys())
        game.turn_idx = 0
        game.scores = {uid: 0 for uid in game.alive}
        game.correct_counts = {uid: 0 for uid in game.alive}

        await context.bot.send_message(
            chat_id=game.chat_id,
            text="🚀 <b>Game starting!</b> Turn order: "
            + " → ".join(html.escape(game.players[u]) for u in game.alive),
            parse_mode=ParseMode.HTML,
        )
        await self._ask_question(context, game)

    def _pick_song(self, game: Game) -> dict:
        if len(game.used_song_ids) >= len(self.songs):
            game.used_song_ids.clear()
        while True:
            song = random.choice(self.songs)
            if song["id"] not in game.used_song_ids:
                game.used_song_ids.add(song["id"])
                return song

    def _question_text(self, game: Game, remaining: int) -> str:
        uid = game.alive[game.turn_idx]
        name = game.players[uid]
        line = html.escape(game.current_song["song"])
        heading = (
            "🏁 <b>Final question!</b> Answer correctly to seal your victory:"
            if game.final_round
            else f"🎵 Question for {mention(uid, name)}:"
        )
        return (
            f"{heading}\n"
            f'"<i>{line}</i>"\n\n'
            f"Name the movie or a singer of this song!\n"
            f"⏱ Time remaining: <b>{remaining}</b> seconds"
        )

    async def _ask_question(self, context: ContextTypes.DEFAULT_TYPE, game: Game):
        game.current_song = self._pick_song(game)
        game.awaiting_answer = True

        msg = await context.bot.send_message(
            chat_id=game.chat_id,
            text=self._question_text(game, config.QUESTION_TIME_SECONDS),
            parse_mode=ParseMode.HTML,
        )
        game.question_msg_id = msg.message_id
        game.question_task = asyncio.create_task(
            self._run_question_timer(context, game.chat_id)
        )

    async def _run_question_timer(self, context: ContextTypes.DEFAULT_TYPE, chat_id: int):
        try:
            remaining = config.QUESTION_TIME_SECONDS
            while remaining > config.QUESTION_TICK_SECONDS:
                await asyncio.sleep(config.QUESTION_TICK_SECONDS)
                game = self.games.get(chat_id)
                if not game or game.state != "running" or not game.awaiting_answer:
                    return
                remaining -= config.QUESTION_TICK_SECONDS
                try:
                    await context.bot.edit_message_text(
                        chat_id=game.chat_id,
                        message_id=game.question_msg_id,
                        text=self._question_text(game, remaining),
                        parse_mode=ParseMode.HTML,
                    )
                except BadRequest as e:
                    if "not modified" not in str(e).lower():
                        logger.warning("Failed to edit question message: %s", e)

            await asyncio.sleep(config.QUESTION_TICK_SECONDS)
            game = self.games.get(chat_id)
            if not game or game.state != "running":
                return
            if not await self._try_claim_answer(game):
                return  # answer arrived right as the timer fired
            await self._on_wrong_or_timeout(context, game, reason="timeout")
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("Question timer crashed for chat %s", chat_id)

    async def _try_claim_answer(self, game: Game) -> bool:
        async with game.lock:
            if game.awaiting_answer:
                game.awaiting_answer = False
                return True
            return False

    async def _on_correct_answer(self, context: ContextTypes.DEFAULT_TYPE, game: Game):
        uid = game.alive[game.turn_idx]
        name = game.players[uid]
        game.scores[uid] += config.POINTS_PER_CORRECT
        game.correct_counts[uid] += 1

        song = game.current_song
        try:
            await context.bot.edit_message_text(
                chat_id=game.chat_id,
                message_id=game.question_msg_id,
                text=(
                    f"✅ Correct! {mention(uid, name)} scored "
                    f"+{config.POINTS_PER_CORRECT} points!\n"
                    f"🎬 \"{html.escape(song['song'])}\" — {html.escape(song['movie'])}"
                ),
                parse_mode=ParseMode.HTML,
            )
        except BadRequest:
            pass

        if game.final_round:
            # The sole survivor just nailed their confirmation question —
            # game over, and they earned real points doing it.
            await self._end_game(context, game)
            return

        game.turn_idx = (game.turn_idx + 1) % len(game.alive)
        await self._ask_question(context, game)

    async def _on_wrong_or_timeout(self, context: ContextTypes.DEFAULT_TYPE, game: Game, reason: str):
        uid = game.alive[game.turn_idx]
        name = game.players[uid]
        song = game.current_song

        if reason == "timeout":
            headline = f"⏰ Time's up! {mention(uid, name)} didn't answer in time."
        else:
            headline = f"❌ Wrong answer, {mention(uid, name)}!"

        if game.final_round:
            # They're the last one standing regardless — nobody else is
            # left to eliminate them. They win by survival, but missed
            # the chance to add bonus points on their final question.
            try:
                await context.bot.edit_message_text(
                    chat_id=game.chat_id,
                    message_id=game.question_msg_id,
                    text=(
                        f"{headline}\n"
                        f"🎬 Correct answer: \"{html.escape(song['song'])}\" — "
                        f"{html.escape(song['movie'])}\n"
                        f"🏆 {mention(uid, name)} is still the last one standing — game over!"
                    ),
                    parse_mode=ParseMode.HTML,
                )
            except BadRequest:
                pass
            await self._end_game(context, game)
            return

        try:
            await context.bot.edit_message_text(
                chat_id=game.chat_id,
                message_id=game.question_msg_id,
                text=(
                    f"{headline}\n"
                    f"🎬 Correct answer: \"{html.escape(song['song'])}\" — "
                    f"{html.escape(song['movie'])}\n"
                    f"🚪 {mention(uid, name)} is eliminated!"
                ),
                parse_mode=ParseMode.HTML,
            )
        except BadRequest:
            pass

        del game.alive[game.turn_idx]
        if game.turn_idx >= len(game.alive):
            game.turn_idx = 0

        if len(game.alive) == 1:
            # One player left — give them a final question to try to
            # earn points and confirm the win, rather than crowning them
            # a winner with zero contribution.
            game.final_round = True
            await self._ask_question(context, game)
        else:
            await self._ask_question(context, game)

    async def _end_game(self, context: ContextTypes.DEFAULT_TYPE, game: Game):
        winner_uid = game.alive[0] if game.alive else None

        ranking = sorted(
            game.players.keys(), key=lambda u: game.scores.get(u, 0), reverse=True
        )

        medals = ["🥇", "🥈", "🥉"]
        lines = ["🏁 <b>Game Over!</b>\n"]
        if winner_uid is not None:
            lines.append(
                f"🏆 Winner: {mention(winner_uid, game.players[winner_uid])} "
                f"with {game.scores.get(winner_uid, 0)} points!\n"
            )
        lines.append("📊 <b>Final Scores</b>")

        all_time_lines = ["\n📈 <b>All-Time Points (this group)</b>"]
        for i, uid in enumerate(ranking):
            name = game.players[uid]
            prefix = medals[i] if i < 3 else f"{i + 1}."
            lines.append(
                f"{prefix} {html.escape(name)} — {game.scores.get(uid, 0)} pts "
                f"(✅ {game.correct_counts.get(uid, 0)} correct)"
            )
            record = storage.record_game_result(
                chat_id=game.chat_id,
                user_id=uid,
                name=name,
                points_earned=game.scores.get(uid, 0),
                correct_answers=game.correct_counts.get(uid, 0),
                is_winner=(uid == winner_uid),
            )
            all_time_lines.append(
                f"• {html.escape(name)} — {record['total_points']} pts total"
            )

        text = "\n".join(lines) + "\n" + "\n".join(all_time_lines)
        text += f"\n\nMade with ❤️ by {config.BOT_USERNAME_CREDIT}"

        await context.bot.send_message(
            chat_id=game.chat_id, text=text, parse_mode=ParseMode.HTML
        )

        del self.games[game.chat_id]

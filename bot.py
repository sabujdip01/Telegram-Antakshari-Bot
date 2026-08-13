"""
Antakshari Telegram Bot — entry point.

Run with:
    python bot.py

Requires the BOT_TOKEN environment variable (or a .env file, see
.env.example) to be set to your Telegram Bot API token from @BotFather.
"""

import logging
import sys

from telegram import BotCommand
from telegram.ext import Application, CommandHandler, MessageHandler, filters

import config
from game import GameManager

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

COMMANDS = [
    BotCommand("start", "Welcome message & how to play"),
    BotCommand("play", "Start a new game lobby"),
    BotCommand("join", "Join the open game lobby"),
    BotCommand("stats", "Show this group's leaderboard"),
]


async def post_init(application: Application) -> None:
    await application.bot.set_my_commands(COMMANDS)
    logger.info("Bot commands registered.")


def main() -> None:
    if not config.BOT_TOKEN:
        sys.exit(
            "ERROR: BOT_TOKEN is not set. Copy .env.example to .env and add "
            "your Telegram bot token from @BotFather."
        )

    application = Application.builder().token(config.BOT_TOKEN).post_init(post_init).build()

    manager = GameManager()

    application.add_handler(CommandHandler("start", manager.cmd_start))
    application.add_handler(CommandHandler("play", manager.cmd_play))
    application.add_handler(CommandHandler("join", manager.cmd_join))
    application.add_handler(CommandHandler("stats", manager.cmd_stats))

    # Any non-command text in a group is a potential answer to the
    # current question.
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.GROUPS, manager.handle_message)
    )

    logger.info("Starting Antakshari Bot...")
    application.run_polling(allowed_updates=["message"])


if __name__ == "__main__":
    main()

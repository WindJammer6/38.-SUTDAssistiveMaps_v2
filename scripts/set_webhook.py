"""Tells Telegram where Sam runs. Needs TELEGRAM_BOT_TOKEN, and WEBHOOK_SECRET to turn it on.

    python scripts/set_webhook.py https://...    send messages to Sam at this address
    python scripts/set_webhook.py --off          stop, so Sam can run on a laptop again

A bot can use a webhook or a laptop, never both: turning the webhook on stops a laptop copy.
"""

import asyncio
import os
import sys
from pathlib import Path

from telegram import Bot, BotCommand

sys.path.append(str(Path(__file__).resolve().parents[1] / "src"))
from sam.telegram_bot import COMMANDS  # noqa: E402


async def main(target: str) -> None:
    async with Bot(os.environ["TELEGRAM_BOT_TOKEN"]) as bot:
        if target == "--off":
            await bot.delete_webhook()
        else:
            await bot.set_webhook(
                target.rstrip("/") + "/telegram",
                secret_token=os.environ["WEBHOOK_SECRET"],
                allowed_updates=["message", "edited_message", "callback_query"],
                max_connections=10,  # messages sent to Sam at the same time
            )
            await bot.set_my_commands([BotCommand(*item) for item in COMMANDS.items()])
        print(f"@{bot.username}: webhook {'off' if target == '--off' else 'on'}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not (sys.argv[1] == "--off" or sys.argv[1].startswith("https://")):
        raise SystemExit(__doc__)
    asyncio.run(main(sys.argv[1]))

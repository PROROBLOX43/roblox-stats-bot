# Roblox Stats Bot

**A free, self-hosted Discord bot that shows live Roblox game and player stats — perfect for game studios, fan servers and dev communities.**

No Roblox API key needed. Python, ~400 lines, easy to extend.

## Commands

| Command | What you get |
|---|---|
| `/game <place id or link>` | Live players, visits, favorites, like %, server size, last update, game icon |
| `/user <username>` | Display name, join date, friends, followers, verified badge, headshot |
| `/track <place> [minutes]` | Posts a **live stats panel** that edits itself every few minutes — pin it in your community's `#stats` channel |
| `/untrack <place>` | Stops live panels for that game in this server |

`/track` and `/untrack` need the *Manage Channels* permission by default (server admins can change this under Integrations). Each Discord server can have up to 10 live panels, and panels survive bot restarts.

```
/game https://www.roblox.com/games/920587237/Adopt-Me

Adopt Me!                       by Uplift Games
🟢 Playing  625K   👣 Visits  45.6B   ⭐ Favorites 30.5M
👍 Likes    86.4%  👥 Server size 48  🛠️ Updated Nov 30, 2026
```

## Run it

1. **Create the bot:** go to the [Discord Developer Portal](https://discord.com/developers/applications) → *New Application* → *Bot* → *Reset Token* and copy the token.
2. **Invite it:** *OAuth2 → URL Generator* → tick `bot` and `applications.commands`, plus the bot permissions *Send Messages*, *Embed Links* and *Read Message History* → open the URL.
3. **Install and start:**

```bash
git clone https://github.com/PROROBLOX43/roblox-stats-bot
cd roblox-stats-bot
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # then paste your token into .env
python bot.py
```

Global slash commands can take up to an hour to appear the first time. Set `DEV_GUILD_ID` in `.env` to your test server's id to get them instantly while testing.

Hosting: any machine that runs Python 3.10+ works — a Raspberry Pi, a $5 VPS, Railway, or a free-tier host.

## Use the Roblox client in your own code

`roblox_api.py` has no Discord code in it, so you can reuse it in any Python project:

```python
import asyncio
from roblox_api import RobloxClient

async def main():
    client = RobloxClient()
    game = await client.game(920587237)
    print(game.name, game.playing, game.like_ratio)
    await client.close()

asyncio.run(main())
```

Responses are cached for 30 seconds so busy servers don't hit Roblox's rate limits.

## Tests

```bash
python -m unittest discover -s tests -v
```

The tests use canned API responses, so they run offline.

## Ideas / contributing

PRs welcome. Some ideas: player-count milestone alerts, a `/compare` command, group stats, badge stats, Docker image.

## License

MIT © QuartzGamesStudios. Not affiliated with Roblox Corporation.

"""Roblox Stats Bot — Roblox game and player stats in Discord with slash commands.

Commands
  /game <place id or link>     live players, visits, favorites, like ratio
  /user <username>             profile, join date, friends, followers
  /track <place> [minutes]     a live stats panel in this channel that updates itself
  /untrack <place>             stop a live panel
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

import discord
from discord import app_commands
from discord.ext import tasks

from roblox_api import (GameStats, NotFound, RobloxAPIError, RobloxClient, UserInfo,
                        format_number, parse_place_id)

log = logging.getLogger("roblox-stats-bot")
TRACK_FILE = Path(os.getenv("TRACK_FILE", "tracked.json"))
MIN_TRACK_MINUTES = 2
ROBLOX_RED = 0xE2231A


# ---------------------------------------------------------------- embeds

def _date(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return discord.utils.format_dt(dt, "D")
    except (ValueError, AttributeError):
        return "—"


def game_embed(g: GameStats, live: bool = False) -> discord.Embed:
    e = discord.Embed(title=g.name, url=g.url, color=ROBLOX_RED,
                      description=f"by **{discord.utils.escape_markdown(g.creator)}**")
    e.add_field(name="🟢 Playing", value=format_number(g.playing))
    e.add_field(name="👣 Visits", value=format_number(g.visits))
    e.add_field(name="⭐ Favorites", value=format_number(g.favorites))
    ratio = g.like_ratio
    e.add_field(name="👍 Likes", value=f"{ratio}%" if ratio is not None else "—")
    e.add_field(name="👥 Server size", value=str(g.max_players or "—"))
    e.add_field(name="🛠️ Updated", value=_date(g.updated))
    if g.icon_url:
        e.set_thumbnail(url=g.icon_url)
    footer = f"Place {g.place_id} · Universe {g.universe_id}"
    if live:
        footer += " · live panel, updates automatically"
    e.set_footer(text=footer)
    e.timestamp = datetime.now(timezone.utc)
    return e


def user_embed(u: UserInfo) -> discord.Embed:
    title = u.display_name if u.display_name == u.name else f"{u.display_name} (@{u.name})"
    if u.has_verified_badge:
        title += " ☑️"
    e = discord.Embed(title=title, url=u.url, color=ROBLOX_RED)
    if u.description:
        e.description = discord.utils.escape_markdown(u.description[:300])
    e.add_field(name="Joined", value=_date(u.created))
    e.add_field(name="Friends", value=format_number(u.friends))
    e.add_field(name="Followers", value=format_number(u.followers))
    if u.is_banned:
        e.add_field(name="Status", value="⛔ Banned", inline=False)
    if u.headshot_url:
        e.set_thumbnail(url=u.headshot_url)
    e.set_footer(text=f"User ID {u.id}")
    return e


def error_embed(message: str) -> discord.Embed:
    return discord.Embed(description=f"⚠️ {message}", color=0x808080)


# ---------------------------------------------------------------- bot

class StatsBot(discord.Client):
    def __init__(self) -> None:
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        self.roblox = RobloxClient()
        # message_id -> {"channel": id, "place": id, "minutes": n, "last": unix}
        self.tracked: Dict[str, dict] = self._load_tracked()

    def _load_tracked(self) -> Dict[str, dict]:
        try:
            return json.loads(TRACK_FILE.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def save_tracked(self) -> None:
        TRACK_FILE.write_text(json.dumps(self.tracked, indent=2))

    async def setup_hook(self) -> None:
        guild_id = os.getenv("DEV_GUILD_ID")
        if guild_id:  # instant command updates while developing
            guild = discord.Object(id=int(guild_id))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()
        self.update_panels.start()

    async def close(self) -> None:
        await self.roblox.close()
        await super().close()

    @tasks.loop(minutes=1)
    async def update_panels(self) -> None:
        now = datetime.now(timezone.utc).timestamp()
        for message_id, info in list(self.tracked.items()):
            if now - info.get("last", 0) < info["minutes"] * 60 - 5:
                continue
            info["last"] = now
            channel = self.get_channel(info["channel"])
            if not isinstance(channel, discord.abc.Messageable):
                continue
            try:
                stats = await self.roblox.game(info["place"])
                message = await channel.fetch_message(int(message_id))  # type: ignore[union-attr]
                await message.edit(embed=game_embed(stats, live=True))
            except discord.NotFound:
                log.info("Panel %s was deleted, untracking", message_id)
                self.tracked.pop(message_id, None)
            except (RobloxAPIError, discord.HTTPException) as exc:
                log.warning("Could not update panel %s: %s", message_id, exc)
        self.save_tracked()

    @update_panels.before_loop
    async def _wait_ready(self) -> None:
        await self.wait_until_ready()


bot = StatsBot()


async def _resolve_place(interaction: discord.Interaction, place: str) -> Optional[int]:
    place_id = parse_place_id(place)
    if place_id is None:
        await interaction.followup.send(embed=error_embed("Give me a place id or a roblox.com/games/… link."),
                                        ephemeral=True)
    return place_id


@bot.tree.command(name="game", description="Live stats for a Roblox game")
@app_commands.describe(place="Place id or game link")
async def game_cmd(interaction: discord.Interaction, place: str) -> None:
    await interaction.response.defer()
    place_id = await _resolve_place(interaction, place)
    if place_id is None:
        return
    try:
        stats = await bot.roblox.game(place_id)
    except NotFound:
        await interaction.followup.send(embed=error_embed(f"No game found for place `{place_id}`."))
        return
    except RobloxAPIError as exc:
        await interaction.followup.send(embed=error_embed(str(exc)))
        return
    await interaction.followup.send(embed=game_embed(stats))


@bot.tree.command(name="user", description="Look up a Roblox player")
@app_commands.describe(username="Roblox username (not display name)")
async def user_cmd(interaction: discord.Interaction, username: str) -> None:
    await interaction.response.defer()
    try:
        info = await bot.roblox.user(username.strip().lstrip("@"))
    except NotFound:
        await interaction.followup.send(embed=error_embed(f"No Roblox user called `{username}`."))
        return
    except RobloxAPIError as exc:
        await interaction.followup.send(embed=error_embed(str(exc)))
        return
    await interaction.followup.send(embed=user_embed(info))


@bot.tree.command(name="track", description="Post a live stats panel that updates itself")
@app_commands.describe(place="Place id or game link", minutes="How often to update (default 5)")
@app_commands.default_permissions(manage_channels=True)
@app_commands.guild_only()
async def track_cmd(interaction: discord.Interaction, place: str,
                    minutes: app_commands.Range[int, MIN_TRACK_MINUTES, 1440] = 5) -> None:
    await interaction.response.defer()
    place_id = await _resolve_place(interaction, place)
    if place_id is None:
        return
    if sum(1 for t in bot.tracked.values() if t.get("guild") == interaction.guild_id) >= 10:
        await interaction.followup.send(embed=error_embed("This server already has 10 live panels. Remove one with /untrack."))
        return
    try:
        stats = await bot.roblox.game(place_id)
    except RobloxAPIError as exc:
        await interaction.followup.send(embed=error_embed(str(exc) if not isinstance(exc, NotFound)
                                                          else f"No game found for place `{place_id}`."))
        return
    message = await interaction.followup.send(embed=game_embed(stats, live=True), wait=True)
    bot.tracked[str(message.id)] = {
        "guild": interaction.guild_id, "channel": interaction.channel_id, "place": stats.place_id,
        "minutes": minutes, "last": datetime.now(timezone.utc).timestamp(),
    }
    bot.save_tracked()


@bot.tree.command(name="untrack", description="Stop live panels for a game in this server")
@app_commands.describe(place="Place id or game link")
@app_commands.default_permissions(manage_channels=True)
@app_commands.guild_only()
async def untrack_cmd(interaction: discord.Interaction, place: str) -> None:
    await interaction.response.defer(ephemeral=True)
    place_id = await _resolve_place(interaction, place)
    if place_id is None:
        return
    removed = [mid for mid, t in bot.tracked.items()
               if t.get("guild") == interaction.guild_id and t["place"] == place_id]
    for mid in removed:
        bot.tracked.pop(mid)
    bot.save_tracked()
    text = f"Stopped {len(removed)} live panel(s)." if removed else "No live panels for that game here."
    await interaction.followup.send(text, ephemeral=True)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        from dotenv import load_dotenv  # optional
        load_dotenv()
    except ImportError:
        pass
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise SystemExit("Set DISCORD_TOKEN (see .env.example).")
    bot.run(token, log_handler=None)


if __name__ == "__main__":
    main()

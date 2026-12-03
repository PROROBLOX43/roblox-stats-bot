"""Tiny async client for Roblox's public web APIs (no API key needed).

Kept free of any Discord code so it can be reused in other bots or scripts.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

import aiohttp

FetchJson = Callable[[str, str, Optional[dict]], Awaitable[Any]]


class RobloxAPIError(Exception):
    """Raised when Roblox returns an error or an unexpected response."""


class NotFound(RobloxAPIError):
    """The game or user does not exist."""


# ---------------------------------------------------------------- helpers

_PLACE_URL = re.compile(r"roblox\.com/(?:[a-z]{2}/)?games/(\d+)", re.IGNORECASE)


def parse_place_id(text: str) -> Optional[int]:
    """Accepts a place id ("920587237") or a game link and returns the place id."""
    text = text.strip()
    if text.isdigit():
        return int(text)
    m = _PLACE_URL.search(text)
    return int(m.group(1)) if m else None


def format_number(n: Optional[float]) -> str:
    """1234 -> 1.2K, 5_600_000 -> 5.6M. Keeps small numbers exact."""
    if n is None:
        return "—"
    n = float(n)
    for value, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(n) >= value:
            s = f"{n / value:.1f}".rstrip("0").rstrip(".")
            return f"{s}{suffix}"
    return f"{int(n):,}"


def like_ratio(up: int, down: int) -> Optional[float]:
    total = up + down
    return round(up / total * 100, 1) if total else None


# ---------------------------------------------------------------- data

@dataclass
class GameStats:
    place_id: int
    universe_id: int
    name: str
    creator: str
    playing: int
    visits: int
    favorites: int
    max_players: int
    up_votes: int
    down_votes: int
    created: str
    updated: str
    icon_url: Optional[str]

    @property
    def like_ratio(self) -> Optional[float]:
        return like_ratio(self.up_votes, self.down_votes)

    @property
    def url(self) -> str:
        return f"https://www.roblox.com/games/{self.place_id}"


@dataclass
class UserInfo:
    id: int
    name: str
    display_name: str
    created: str
    is_banned: bool
    has_verified_badge: bool
    description: str
    friends: Optional[int]
    followers: Optional[int]
    headshot_url: Optional[str]

    @property
    def url(self) -> str:
        return f"https://www.roblox.com/users/{self.id}/profile"


# ---------------------------------------------------------------- client

class RobloxClient:
    """Async client with a small in-memory cache so busy servers don't hammer Roblox."""

    def __init__(self, fetch_json: Optional[FetchJson] = None, cache_seconds: float = 30.0):
        self._session: Optional[aiohttp.ClientSession] = None
        self._fetch_override = fetch_json
        self._cache: Dict[Tuple[str, str, str], Tuple[float, Any]] = {}
        self.cache_seconds = cache_seconds

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def _fetch(self, method: str, url: str, body: Optional[dict] = None) -> Any:
        key = (method, url, repr(body))
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] < self.cache_seconds:
            return hit[1]
        if self._fetch_override:
            data = await self._fetch_override(method, url, body)
        else:
            if self._session is None or self._session.closed:
                self._session = aiohttp.ClientSession(
                    timeout=aiohttp.ClientTimeout(total=10),
                    headers={"User-Agent": "roblox-stats-bot (+https://github.com/PROROBLOX43/roblox-stats-bot)"},
                )
            async with self._session.request(method, url, json=body) as resp:
                if resp.status == 404:
                    raise NotFound(url)
                if resp.status == 429:
                    raise RobloxAPIError("Roblox is rate limiting us, try again in a minute.")
                if resp.status >= 400:
                    raise RobloxAPIError(f"Roblox returned HTTP {resp.status}")
                data = await resp.json()
        self._cache[key] = (time.monotonic(), data)
        return data

    async def universe_id(self, place_id: int) -> int:
        data = await self._fetch("GET", f"https://apis.roblox.com/universes/v1/places/{place_id}/universe")
        uid = data.get("universeId") if isinstance(data, dict) else None
        if not uid:
            raise NotFound(f"place {place_id}")
        return int(uid)

    async def game(self, place_id: int) -> GameStats:
        uid = await self.universe_id(place_id)
        games = await self._fetch("GET", f"https://games.roblox.com/v1/games?universeIds={uid}")
        votes = await self._fetch("GET", f"https://games.roblox.com/v1/games/votes?universeIds={uid}")
        icons = await self._fetch(
            "GET", f"https://thumbnails.roblox.com/v1/games/icons?universeIds={uid}&size=512x512&format=Png")
        g = _first(games, f"universe {uid}")
        v = _first(votes, None) or {}
        icon = _first(icons, None) or {}
        return GameStats(
            place_id=int(g.get("rootPlaceId") or place_id),
            universe_id=uid,
            name=g.get("name", "Unknown"),
            creator=(g.get("creator") or {}).get("name", "Unknown"),
            playing=int(g.get("playing") or 0),
            visits=int(g.get("visits") or 0),
            favorites=int(g.get("favoritedCount") or 0),
            max_players=int(g.get("maxPlayers") or 0),
            up_votes=int(v.get("upVotes") or 0),
            down_votes=int(v.get("downVotes") or 0),
            created=g.get("created", ""),
            updated=g.get("updated", ""),
            icon_url=icon.get("imageUrl") if icon.get("state") == "Completed" else None,
        )

    async def user(self, username: str) -> UserInfo:
        lookup = await self._fetch("POST", "https://users.roblox.com/v1/usernames/users",
                                   {"usernames": [username], "excludeBannedUsers": False})
        uid = int(_first(lookup, f"user {username}")["id"])
        u = await self._fetch("GET", f"https://users.roblox.com/v1/users/{uid}")
        friends = await self._safe_count(f"https://friends.roblox.com/v1/users/{uid}/friends/count")
        followers = await self._safe_count(f"https://friends.roblox.com/v1/users/{uid}/followers/count")
        shots = await self._fetch(
            "GET", f"https://thumbnails.roblox.com/v1/users/avatar-headshot?userIds={uid}&size=420x420&format=Png")
        shot = _first(shots, None) or {}
        return UserInfo(
            id=uid,
            name=u.get("name", username),
            display_name=u.get("displayName", username),
            created=u.get("created", ""),
            is_banned=bool(u.get("isBanned")),
            has_verified_badge=bool(u.get("hasVerifiedBadge")),
            description=(u.get("description") or "").strip(),
            friends=friends,
            followers=followers,
            headshot_url=shot.get("imageUrl") if shot.get("state") == "Completed" else None,
        )

    async def _safe_count(self, url: str) -> Optional[int]:
        try:
            data = await self._fetch("GET", url)
            return int(data.get("count"))
        except (RobloxAPIError, aiohttp.ClientError, TypeError, ValueError, AttributeError):
            return None


def _first(payload: Any, missing: Optional[str]) -> Any:
    items = payload.get("data") if isinstance(payload, dict) else None
    if items:
        return items[0]
    if missing is None:
        return None
    raise NotFound(missing)

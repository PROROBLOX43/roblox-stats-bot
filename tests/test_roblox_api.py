import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from roblox_api import NotFound, RobloxClient, format_number, like_ratio, parse_place_id  # noqa: E402

FAKE = {
    "https://apis.roblox.com/universes/v1/places/920587237/universe": {"universeId": 383310974},
    "https://games.roblox.com/v1/games?universeIds=383310974": {"data": [{
        "rootPlaceId": 920587237, "name": "Adopt Me!", "creator": {"name": "Uplift Games"},
        "playing": 151234, "visits": 41000000000, "favoritedCount": 30500000, "maxPlayers": 48,
        "created": "2017-06-14T00:00:00Z", "updated": "2026-11-30T12:00:00Z"}]},
    "https://games.roblox.com/v1/games/votes?universeIds=383310974": {"data": [{"upVotes": 900, "downVotes": 100}]},
    "https://thumbnails.roblox.com/v1/games/icons?universeIds=383310974&size=512x512&format=Png":
        {"data": [{"state": "Completed", "imageUrl": "https://tr.rbxcdn.com/icon.png"}]},
    "https://users.roblox.com/v1/usernames/users": {"data": [{"id": 1, "name": "Roblox"}]},
    "https://users.roblox.com/v1/users/1": {"name": "Roblox", "displayName": "Roblox", "created": "2006-02-27T21:06:40Z",
                                           "isBanned": False, "hasVerifiedBadge": True, "description": "Welcome!"},
    "https://friends.roblox.com/v1/users/1/friends/count": {"count": 0},
    "https://friends.roblox.com/v1/users/1/followers/count": {"count": 12000000},
    "https://thumbnails.roblox.com/v1/users/avatar-headshot?userIds=1&size=420x420&format=Png":
        {"data": [{"state": "Pending", "imageUrl": None}]},
}


def make_client():
    calls = []

    async def fetch(method, url, body):
        calls.append(url)
        if url not in FAKE:
            raise NotFound(url)
        return FAKE[url]

    return RobloxClient(fetch_json=fetch), calls


class HelperTests(unittest.TestCase):
    def test_parse_place_id(self):
        self.assertEqual(parse_place_id("920587237"), 920587237)
        self.assertEqual(parse_place_id(" https://www.roblox.com/games/920587237/Adopt-Me "), 920587237)
        self.assertEqual(parse_place_id("https://www.roblox.com/de/games/123/x"), 123)
        self.assertIsNone(parse_place_id("adopt me"))

    def test_format_number(self):
        self.assertEqual(format_number(999), "999")
        self.assertEqual(format_number(1000), "1K")
        self.assertEqual(format_number(1250), "1.2K")
        self.assertEqual(format_number(41_000_000_000), "41B")
        self.assertEqual(format_number(5_600_000), "5.6M")
        self.assertEqual(format_number(None), "—")

    def test_like_ratio(self):
        self.assertEqual(like_ratio(900, 100), 90.0)
        self.assertIsNone(like_ratio(0, 0))


class ClientTests(unittest.TestCase):
    def test_game(self):
        client, _ = make_client()
        g = asyncio.run(client.game(920587237))
        self.assertEqual(g.name, "Adopt Me!")
        self.assertEqual(g.creator, "Uplift Games")
        self.assertEqual(g.playing, 151234)
        self.assertEqual(g.like_ratio, 90.0)
        self.assertEqual(g.icon_url, "https://tr.rbxcdn.com/icon.png")
        self.assertEqual(g.url, "https://www.roblox.com/games/920587237")

    def test_unknown_game(self):
        client, _ = make_client()
        with self.assertRaises(NotFound):
            asyncio.run(client.game(1))

    def test_user(self):
        client, _ = make_client()
        u = asyncio.run(client.user("Roblox"))
        self.assertEqual(u.id, 1)
        self.assertTrue(u.has_verified_badge)
        self.assertEqual(u.followers, 12000000)
        self.assertIsNone(u.headshot_url)  # thumbnail still pending

    def test_cache(self):
        client, calls = make_client()

        async def twice():
            await client.game(920587237)
            await client.game(920587237)

        asyncio.run(twice())
        self.assertEqual(len(calls), 4)  # second lookup fully cached


class EmbedTests(unittest.TestCase):
    def test_embeds_build(self):
        try:
            import bot
        except ImportError:
            self.skipTest("discord.py not installed")
        client, _ = make_client()
        g = asyncio.run(client.game(920587237))
        e = bot.game_embed(g, live=True)
        self.assertEqual(e.title, "Adopt Me!")
        self.assertIn("live panel", e.footer.text)
        u = asyncio.run(client.user("Roblox"))
        self.assertIn("☑️", bot.user_embed(u).title)


if __name__ == "__main__":
    unittest.main()

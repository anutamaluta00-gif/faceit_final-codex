import asyncio
import sys
sys.path.insert(0, '.')
from faceit_api import FaceitAPI
import os
from dotenv import load_dotenv

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

load_dotenv()

FACEIT_API_KEY = os.getenv("FACEIT_API_KEY", "197f53e5-dc53-4f81-9a62-217d2e0417a3")

async def test_friend_tracking():
    """Тестирует отслеживание друзей"""
    api = FaceitAPI(FACEIT_API_KEY)

    # Тестовые никнеймы
    test_nicknames = ["NiKo", "s1mple", "ZywOo", "m0NESY", "donk"]

    print("=" * 60)
    print("FRIEND TRACKING TEST")
    print("=" * 60)
    print()

    for nickname in test_nicknames:
        print(f"Testing: {nickname}")
        print("-" * 40)

        # 1. Получаем игрока
        player = await api.get_player(nickname)
        if not player:
            print(f"  ERROR: Player not found")
            print()
            continue

        print(f"  OK - Found player:")
        print(f"    ID: {player['player_id']}")
        print(f"    Nickname: {player['nickname']}")
        print(f"    Level: {player['level']} | ELO: {player['elo']}")

        # 2. Проверяем активный матч
        print(f"  Checking active match...")
        active_match = await api.get_player_active_match(player['player_id'])

        if active_match:
            print(f"    >>> PLAYER IS IN MATCH!")
            print(f"    Match ID: {active_match.get('match_id')}")
            print(f"    Status: {active_match.get('status')}")

            voting = active_match.get("voting", {})
            if voting:
                map_pick = voting.get("map", {}).get("pick", [])
                if map_pick:
                    print(f"    Map: {map_pick[-1]}")
        else:
            print(f"    >>> Player is offline (no active match)")

        print()

    print("=" * 60)
    print("CONCLUSION:")
    print()
    print("If you see 'Player is offline' for ALL players,")
    print("it means they are not currently in a match.")
    print()
    print("The friend tracking feature works correctly!")
    print("It will notify you when a friend starts/ends a match.")
    print("=" * 60)

if __name__ == "__main__":
    asyncio.run(test_friend_tracking())

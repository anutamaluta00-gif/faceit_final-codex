import asyncio
import aiohttp
import os
import sys
from dotenv import load_dotenv

# Fix encoding for Windows console
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

load_dotenv()

FACEIT_API_KEY = os.getenv("FACEIT_API_KEY", "197f53e5-dc53-4f81-9a62-217d2e0417a3")
FACEIT_DATA = "https://open.faceit.com/data/v4"

async def test_player_info(nickname: str):
    """Тестирует получение информации об игроке"""
    headers = {
        "Authorization": f"Bearer {FACEIT_API_KEY}",
        "Accept": "application/json"
    }

    async with aiohttp.ClientSession() as session:
        # 1. Получаем player_id (без game filter)
        url = f"{FACEIT_DATA}/players"
        print(f"Requesting: {url}")
        print(f"Params: nickname={nickname}")
        async with session.get(url, headers=headers, params={"nickname": nickname}) as resp:
            print(f"Response status: {resp.status}")
            if resp.status != 200:
                text = await resp.text()
                print(f"ERROR: Cannot get player info")
                print(f"Response body: {text[:200]}")
                return None
            data = await resp.json()
            player_id = data.get("player_id")
            print(f"OK - Player ID: {player_id}")
            print(f"   Nickname: {data.get('nickname')}")
            print(f"   Country: {data.get('country')}")
            print(f"   Games available: {list(data.get('games', {}).keys())}")

        # 2. Проверяем детальную информацию игрока
        url = f"{FACEIT_DATA}/players/{player_id}"
        async with session.get(url, headers=headers) as resp:
            if resp.status != 200:
                print(f"ERROR: Cannot get player details: {resp.status}")
                return None
            data = await resp.json()

            print(f"\nPlayer details:")
            print(f"   Status: {data.get('status', 'N/A')}")
            print(f"   Verified: {data.get('verified', 'N/A')}")

            games = data.get("games", {})
            for game_name in ["cs2", "csgo"]:
                if game_name in games:
                    game_data = games[game_name]
                    print(f"\nGame: {game_name.upper()}")
                    print(f"   Level: {game_data.get('skill_level', 'N/A')}")
                    print(f"   ELO: {game_data.get('faceit_elo', 'N/A')}")
                    print(f"   Region: {game_data.get('region', 'N/A')}")

                    # Проверяем есть ли поле с текущим матчем
                    if "current_match_id" in game_data:
                        print(f"   WARNING: Current Match ID found: {game_data['current_match_id']}")
                    else:
                        print(f"   INFO: Field 'current_match_id' is not present")

        # 3. Проверяем последний матч в истории
        print(f"\nMatch history:")
        for game in ["cs2", "csgo"]:
            url = f"{FACEIT_DATA}/players/{player_id}/history"
            async with session.get(url, headers=headers, params={"game": game, "limit": 1}) as resp:
                if resp.status != 200:
                    continue
                data = await resp.json()
                items = data.get("items", [])
                if items:
                    match = items[0]
                    match_id = match.get("match_id")
                    print(f"\n   Last match ({game}):")
                    print(f"      Match ID: {match_id}")
                    print(f"      Started: {match.get('started_at', 'N/A')}")
                    print(f"      Finished: {match.get('finished_at', 'N/A')}")
                    print(f"      Competition: {match.get('competition_name', 'N/A')}")

                    # Проверяем статус матча
                    if match_id:
                        match_url = f"{FACEIT_DATA}/matches/{match_id}"
                        async with session.get(match_url, headers=headers) as m_resp:
                            if m_resp.status == 200:
                                match_data = await m_resp.json()
                                status = match_data.get("status", "")
                                print(f"      Status: {status}")
                                print(f"      State: {match_data.get('state', 'N/A')}")

                                if status.upper() in ("ONGOING", "READY", "CONFIGURING", "VOTING", "CHECK_IN"):
                                    print(f"      >>> MATCH IS ACTIVE!")
                                else:
                                    print(f"      >>> Match is finished")
                    break

async def main():
    print("=" * 60)
    print("FACEIT API TEST - Active Match Tracking")
    print("=" * 60)

    test_nick = "s1mple"
    print(f"\nTesting with nickname: {test_nick}\n")

    await test_player_info(test_nick)

    print("\n" + "=" * 60)
    print("Conclusion:")
    print("1. If 'current_match_id' is missing - this is normal")
    print("2. API does not provide direct 'is player online' method")
    print("3. Checking via match history is the only way")
    print("=" * 60)

if __name__ == "__main__":
    asyncio.run(main())

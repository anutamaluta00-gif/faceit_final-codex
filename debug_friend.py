import asyncio
import sys
sys.path.insert(0, '.')
from faceit_api import FaceitAPI
import os
from dotenv import load_dotenv

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

load_dotenv()

FACEIT_API_KEY = os.getenv("FACEIT_API_KEY")

async def debug_friend_status(nickname: str):
    """Детальная проверка статуса друга"""
    api = FaceitAPI(FACEIT_API_KEY)

    print("=" * 70)
    print(f"DEBUG: Checking {nickname}")
    print("=" * 70)

    # 1. Получаем игрока
    print("\n[1] Getting player info...")
    player = await api.get_player(nickname)
    if not player:
        print("ERROR: Player not found!")
        return

    player_id = player['player_id']
    print(f"OK - Player ID: {player_id}")
    print(f"    Nickname: {player['nickname']}")
    print(f"    Level: {player['level']} | ELO: {player['elo']}")

    # 2. Проверяем через основной endpoint
    print(f"\n[2] Checking player endpoint...")
    url = f"https://open.faceit.com/data/v4/players/{player_id}"
    data = await api._get(url)
    if data:
        games = data.get("games", {})
        print(f"    Games available: {list(games.keys())}")
        for game_name in ["cs2", "csgo"]:
            if game_name in games:
                game_data = games[game_name]
                print(f"\n    {game_name.upper()}:")
                print(f"      Region: {game_data.get('region')}")
                print(f"      Game player ID: {game_data.get('game_player_id')}")
                if "current_match_id" in game_data:
                    print(f"      >>> CURRENT_MATCH_ID: {game_data['current_match_id']}")
                else:
                    print(f"      current_match_id: NOT PRESENT")

    # 3. Проверяем историю матчей
    print(f"\n[3] Checking match history...")
    for game in ["cs2", "csgo"]:
        print(f"\n  Game: {game}")
        hist_url = f"https://open.faceit.com/data/v4/players/{player_id}/history"
        hist = await api._get(hist_url, params={"game": game, "limit": 3})

        if not hist or not hist.get("items"):
            print(f"    No history found")
            continue

        matches = hist["items"]
        print(f"    Found {len(matches)} recent matches:")

        for i, match in enumerate(matches):
            match_id = match.get("match_id")
            started = match.get("started_at")
            finished = match.get("finished_at")

            print(f"\n    Match {i+1}:")
            print(f"      ID: {match_id}")
            print(f"      Started: {started}")
            print(f"      Finished: {finished}")

            if match_id:
                # Проверяем детали матча
                match_url = f"https://open.faceit.com/data/v4/matches/{match_id}"
                match_data = await api._get(match_url)
                if match_data:
                    status = match_data.get("status", "")
                    state = match_data.get("state", "")
                    print(f"      Status: {status}")
                    print(f"      State: {state}")

                    if status.upper() in ("ONGOING", "READY", "CONFIGURING", "VOTING", "CHECK_IN", "MANUAL_RESULT"):
                        print(f"      >>> THIS MATCH IS ACTIVE!")
                    else:
                        print(f"      Match is finished")

    # 4. Проверяем через функцию бота
    print(f"\n[4] Using bot's get_player_active_match()...")
    active_match = await api.get_player_active_match(player_id)
    if active_match:
        print(f"    >>> ACTIVE MATCH FOUND!")
        print(f"    Match ID: {active_match.get('match_id')}")
        print(f"    Status: {active_match.get('status')}")
    else:
        print(f"    >>> NO ACTIVE MATCH")

    print("\n" + "=" * 70)

async def main():
    nickname = input("Enter friend's nickname: ").strip()
    if not nickname:
        print("No nickname provided!")
        return

    await debug_friend_status(nickname)

if __name__ == "__main__":
    asyncio.run(main())

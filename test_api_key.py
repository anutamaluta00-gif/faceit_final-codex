import asyncio
import aiohttp
import os
import sys
from dotenv import load_dotenv

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

load_dotenv()

FACEIT_API_KEY = os.getenv("FACEIT_API_KEY", "197f53e5-dc53-4f81-9a62-217d2e0417a3")
FACEIT_DATA = "https://open.faceit.com/data/v4"

async def test_api_key():
    """Тестирует валидность API ключа"""
    headers = {
        "Authorization": f"Bearer {FACEIT_API_KEY}",
        "Accept": "application/json"
    }

    print(f"API Key (first 20 chars): {FACEIT_API_KEY[:20]}...")
    print(f"API Key length: {len(FACEIT_API_KEY)}")
    print()

    async with aiohttp.ClientSession() as session:
        # Тест 1: Поиск по ID (NiKo - известный игрок)
        test_ids = [
            ("fe4f5024-d6ec-434c-9a2e-754ce6b475e7", "NiKo"),
            ("c2983c0a-e3e4-4f36-91b7-5d0b5f7e8e0f", "ZywOo"),
        ]

        for player_id, name in test_ids:
            url = f"{FACEIT_DATA}/players/{player_id}"
            print(f"Testing with {name} (ID: {player_id[:8]}...)")
            async with session.get(url, headers=headers) as resp:
                print(f"  Status: {resp.status}")
                if resp.status == 200:
                    data = await resp.json()
                    print(f"  SUCCESS! Player: {data.get('nickname')}")
                    print(f"  Games: {list(data.get('games', {}).keys())}")
                    return True
                elif resp.status == 401:
                    print(f"  ERROR: Unauthorized - API key is invalid!")
                    return False
                elif resp.status == 403:
                    print(f"  ERROR: Forbidden - API key doesn't have access")
                    return False
                else:
                    text = await resp.text()
                    print(f"  Response: {text[:100]}")
            print()

        # Тест 2: Поиск рандомного игрока
        search_url = f"{FACEIT_DATA}/search/players"
        print("Testing player search endpoint...")
        async with session.get(search_url, headers=headers, params={"nickname": "player", "limit": 1}) as resp:
            print(f"  Status: {resp.status}")
            if resp.status == 200:
                data = await resp.json()
                print(f"  Search results: {len(data.get('items', []))} players found")
                return True
            else:
                text = await resp.text()
                print(f"  Response: {text[:200]}")

    return False

async def main():
    print("=" * 60)
    print("FACEIT API KEY TEST")
    print("=" * 60)
    print()

    is_valid = await test_api_key()

    print()
    print("=" * 60)
    if is_valid:
        print("RESULT: API Key is VALID and working!")
        print()
        print("The 'friends' feature should work.")
        print("Issue might be with specific player nicknames.")
    else:
        print("RESULT: API Key has issues!")
        print()
        print("Possible reasons:")
        print("1. API key expired or invalid")
        print("2. API key doesn't have required permissions")
        print("3. FACEIT API is down")
        print()
        print("Get a new API key from:")
        print("https://developers.faceit.com/")
    print("=" * 60)

if __name__ == "__main__":
    asyncio.run(main())

"""Quick test to debug the WebSocket connection."""
import asyncio
import websockets

async def test():
    url = "ws://localhost:8004/api/ws/live-transcribe"
    print(f"Connecting to {url}...")
    try:
        async with websockets.connect(url, open_timeout=10) as ws:
            print("Connected! Waiting for ready message (up to 120s)...")
            msg = await asyncio.wait_for(ws.recv(), timeout=120)
            print(f"Got message: {msg}")
    except asyncio.TimeoutError:
        print("TIMEOUT: No message received within 120 seconds")
    except Exception as e:
        print(f"ERROR: {type(e).__name__}: {e}")

asyncio.run(test())

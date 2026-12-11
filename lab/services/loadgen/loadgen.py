"""Synthetic load for the lab chain.

Deterministic profile: 70% ok, 15% fail (500), 10% slow (>=1.2 s), 5% extra ok.
One worker per RATE unit, each looping once per second, so aggregate is about
RATE requests/second minus downstream latency effects. The final JSON is the
traffic evidence used in 07-laboratorio-comparativo.md.
"""
import asyncio
import json
import os
import random
import sys
import time

import httpx

RATE = int(os.getenv("LAB_RATE", "10"))
DURATION = int(os.getenv("LAB_DURATION", "600"))
SEED = int(os.getenv("LAB_SEED", "42"))
TARGET = os.getenv("TARGET_URL", "http://next-web:3000")


def pick_mode(rng: random.Random) -> str:
    roll = rng.random()
    if roll < 0.70:
        return "ok"
    if roll < 0.85:
        return "fail"
    if roll < 0.95:
        return "slow"
    return "ok"


async def wait_ready(client: httpx.AsyncClient) -> bool:
    for _ in range(60):
        try:
            response = await client.get(f"{TARGET}/api/health", timeout=3)
            if response.status_code == 200:
                return True
        except Exception:
            pass
        await asyncio.sleep(2)
    return False


async def worker(
    worker_id: int,
    client: httpx.AsyncClient,
    rng: random.Random,
    deadline: float,
    stats: dict,
) -> None:
    await asyncio.sleep(rng.random())
    while time.monotonic() < deadline:
        mode = pick_mode(rng)
        started = time.monotonic()
        try:
            response = await client.get(
                f"{TARGET}/api/orders", params={"mode": mode}, timeout=20
            )
            status_key = str(response.status_code)
            stats["total"] += 1
            stats["status"][status_key] = stats["status"].get(status_key, 0) + 1
            per_mode = stats["by_mode"].setdefault(mode, {"total": 0, "status": {}})
            per_mode["total"] += 1
            per_mode["status"][status_key] = per_mode["status"].get(status_key, 0) + 1
        except Exception:
            stats["transport_errors"] += 1
        elapsed = time.monotonic() - started
        await asyncio.sleep(max(0.0, 1.0 - elapsed))


async def main() -> None:
    rng = random.Random(SEED)
    stats = {"total": 0, "transport_errors": 0, "status": {}, "by_mode": {}}

    async with httpx.AsyncClient(headers={"user-agent": "lab-loadgen"}) as client:
        if not await wait_ready(client):
            print(json.dumps({"error": "target_not_ready", "target": TARGET}))
            sys.exit(1)

        print(
            f"loadgen start target={TARGET} rate={RATE}/s duration={DURATION}s seed={SEED}",
            flush=True,
        )
        deadline = time.monotonic() + DURATION
        workers = [
            asyncio.create_task(
                worker(i, client, random.Random(SEED + i), deadline, stats)
            )
            for i in range(RATE)
        ]
        await asyncio.gather(*workers)

    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    asyncio.run(main())

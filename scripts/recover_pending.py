import setup
import asyncio
import argparse

from redis.asyncio import Redis

from app.core.config import settings
from app.workers.ingestion_worker import (
    create_group_if_needed,
    recover_pending_messages,
    )

async def main(min_idle_time_ms: int):
    redis = Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True
    )

    try:
        await create_group_if_needed(redis)

        print(
            f"Starting recovery with idle threshold: {min_idle_time_ms} ms",
            flush=True,
        )

        await recover_pending_messages(
            redis,
            min_idle_time_ms=min_idle_time_ms,
        )

        print("Recovery cycle finished.", flush=True)
    finally:
        await redis.aclose()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--min-idle-ms",
        type=int,
        default=300000,
    )
    args = parser.parse_args()

    asyncio.run(main(args.min_idle_ms))

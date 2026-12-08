import setup
import asyncio

from redis.asyncio import Redis

from app.core.config import settings
from app.workers.ingestion_worker import recover_pending_messages

async def main():
    redis = Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True
    )

    try:
        await recover_pending_messages(redis)
    finally:
        await redis.aclose()

if __name__ == "__main__":
    asyncio.run(main())
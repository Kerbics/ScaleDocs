from redis.asyncio import Redis
from redis.exceptions import ResponseError

from app.core.config import settings

redis_client: Redis | None = None

def get_redis() -> Redis:
    global redis_client

    if redis_client is None:
        redis_client = Redis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_timeout = None
        )

    return redis_client

async def close_redis() -> None:
    global redis_client

    if redis_client is not None:
        await redis_client.aclose()
        redis_client = None

async def create_consumer_group() -> None:
    redis = get_redis()

    try:
        await redis.xgroup_create(
            name=settings.REDIS_STREAM_NAME,
            groupname=settings.REDIS_CONSUMER_GROUP,
            id="0",
            mkstream=True
        )
        print(f"Created consumer group: {settings.REDIS_CONSUMER_GROUP}")

    except ResponseError as exc:
        if "BUSYGROUP" in str(exc):
            print(f"Consumer group already exists: {settings.REDIS_CONSUMER_GROUP}")
        else:
            raise
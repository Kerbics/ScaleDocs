import asyncio

from app.core.redis import(
    get_redis,
    create_consumer_group,
    close_redis
)

async def main():
    try:
        redis = get_redis()

        response = await redis.ping()
        print("Redis connection:", response)

        await create_consumer_group()

    finally:
        await close_redis()


if __name__ == "__main__":
    asyncio.run(main())
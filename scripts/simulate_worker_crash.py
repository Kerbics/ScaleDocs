import setup

import asyncio
import os

from redis.asyncio import Redis

from app.core.config import settings
from app.db.locks import document_lock
from app.workers.ingestion_worker import(
    create_group_if_needed,
    start_job_processing,
)

async def main():
    redis = Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
    )

    try:
        await create_group_if_needed(redis)

        messages = await redis.xreadgroup(
            groupname=settings.REDIS_CONSUMER_GROUP,
            consumername="crash-simulator",
            streams={settings.REDIS_STREAM_NAME: "0"},
            count=1,
        )

        if not messages:
            print("No pending message owned by crash-simulator.", flush=True)
            return

        for stream, entries in messages:
            for message_id, data in entries:
                job_id = data.get("job_id")
                document_id = data.get("document_id")

                print(f"Message: {message_id}", flush=True)
                print(f"Job: {job_id}", flush=True)
                print(f"Document: {document_id}", flush=True)

                with document_lock(document_id):
                    started = start_job_processing(job_id, document_id)

                    if not started:
                        print("Could not start job.", flush=True)
                        return

                    print("Job marked as processing.", flush=True)
                    print("Simulating abrupt worker crash now.", flush=True)

                    os._exit(23)

    finally:
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())

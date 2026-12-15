"""A streamed view is provisional until the checked receipt and end of stream."""

import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Request
from fastapi.responses import StreamingResponse
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from .engine import EngineError, encoded
from .part_list import Query, Review, receipt
from .projects import Conflict
from .storage import ObjectUnavailable


class Follow(Query):
    fresh: bool = Field(strict=True)


def packet(value):
    return encoded(value) + b"\n"


async def follow(request: Request, projects, form: Follow):
    query = Query(kind=form.kind, base=form.base)
    work = await run_in_threadpool(Review, projects, query, fresh=form.fresh)

    async def chunks():
        yield packet({"type": "start", "fresh": form.fresh, "proof": receipt(work.view, False)})
        try:
            for _ in work.steps:
                if await request.is_disconnected():
                    return
                event = await run_in_threadpool(work.advance)
                yield packet(event)
            if await request.is_disconnected():
                return
            proof = await run_in_threadpool(work.finish)
            yield packet({"type": "done", "proof": proof})
        except Conflict:
            yield packet({"type": "error", "reason": "changed"})
        except (
            ValueError,
            RuntimeError,
            EngineError,
            ObjectUnavailable,
            psycopg.Error,
            ClientError,
            BotoCoreError,
        ):
            # The HTTP headers have gone out. Send no storage names or
            # exception details and never end this response with a receipt.
            yield packet({"type": "error", "reason": "unavailable"})

    return StreamingResponse(
        chunks(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
    )

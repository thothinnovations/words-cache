import os
from typing import Optional, List

from dotenv import load_dotenv
from redis import asyncio as redis
from redis.commands.json.path import Path as JsonPath

from .helpers import pipeline_redis_calls
from .models import new_antonyms_context
import json

load_dotenv()


class AntonymsContextDb:
    """An async Redis implementation for the antonyms_context database."""

    def __init__(self):
        self.client = None
        endpoint = os.getenv("REDIS_ENDPOINT")
        if endpoint is None:
            raise ValueError("REDIS_ENDPOINT environment variable not set")
        self.redis: redis.Redis = redis.from_url(endpoint, decode_responses=True)
        self.id_counter_key = "antonyms_context:id_counter"

    async def get_next_id(self) -> int:
        """Returns the next auto-incremented ID."""
        return await self.redis.incr(self.id_counter_key)

    async def create_antonyms_context(
            self,
            context_number: int,
            main_word: str,
            related_words: List[str],
            context_tip: Optional[str] = None
    ) -> dict:
        """Initialise a new antonyms_context document."""
        new_id = await self.get_next_id()
        context = new_antonyms_context(
            antonyms_context_id=new_id,
            context_number=context_number,
            main_word=main_word,
            related_words=related_words,
            context_tip=context_tip
        )
        await self.redis.json().set(
            name=f"antonyms_context:{new_id}",
            path=JsonPath.root_path(),
            obj=context,
        )
        return context

    async def get_antonyms_context(self, context_id: int) -> Optional[dict]:
        """
        Return the whole antonyms_context JSON object, or None if it doesn't exist.
        """
        result = await self.redis.json().get(f"antonyms_context:{context_id}")
        if isinstance(result, list):  # Defensive, in case path is used
            return result[0] if result else None
        return result

    async def antonyms_context_exists(self, context_id: int) -> bool:
        """Returns *True* if an antonyms_context JSON exists."""
        return bool(
            await self.redis.exists(f"antonyms_context:{context_id}")
        )

    async def _list_context_keys(
            self,
            main_word: Optional[str] = None,
            limit: int = 0
    ) -> List[str]:
        """
        Returns a `list[str]` containing antonyms_context redis keys.
        Set `limit=0` for no cap.
        """
        limit = limit if (limit > 0) else 10_000

        query = "*"
        if main_word:
            query = f"@main_word:{{{main_word}}}"

        results: list = await self.redis.execute_command(
            "FT.SEARCH",
            "idx:antonyms_context",
            query,
            "NOCONTENT",
            "LIMIT", 0, limit,
            "SORTBY", "udate_created", "DESC"
        )
        return [] if not results else results[1:]

    async def list_antonyms_contexts(
            self,
            main_word: Optional[str] = None,
            limit: int = 0
    ) -> List[dict]:
        """
        Returns a `list[dict]` containing antonyms_contexts.
        Set `limit=0` for no cap. Can filter by `main_word`.
        """
        context_keys = await self._list_context_keys(main_word, limit)
        if not context_keys:
            return []

        # CORREÇÃO: Usar a nova sintaxe para buscar JSON com o pipeline
        pipeline = self.redis.pipeline()
        for key in context_keys:
            pipeline.json().get(key)

        json_results = await pipeline.execute()

        # A nova sintaxe já retorna o objeto JSON decodificado, então não é necessário o json.loads()
        return json_results
import logging
import os
from typing import Optional, List

from dotenv import load_dotenv
from redis import asyncio as redis
from redis.commands.json.path import Path as JsonPath

from .models import new_game_context

load_dotenv()


class GameContextDb:
    """
    Async Redis client para contextos do jogo (Sinônimos ou Antônimos).
    Chaves:
      - antonyms -> antonyms_context:<id>
      - synonyms -> synonyms:<id>
    Índice RediSearch:
      - idx:<prefix>
    """

    def __init__(self, game_mode: str):
        if game_mode not in {"antonyms", "synonyms"}:
            raise ValueError("game_mode precisa ser 'antonyms' ou 'synonyms'")
        self.game_mode = game_mode

        self.prefix = "antonyms_context" if game_mode == "antonyms" else "synonyms"
        self.index_name = f"idx:{self.prefix}"
        self.id_counter_key = f"{self.prefix}:id_counter"

        endpoint = os.getenv("REDIS_ENDPOINT")
        if not endpoint:
            raise ValueError("REDIS_ENDPOINT environment variable not set")
        self.redis: redis.Redis = redis.from_url(endpoint, decode_responses=True)

    def _get_key(self, doc_id: int) -> str:
        return f"{self.prefix}:{doc_id}"

    async def get_next_id(self) -> int:
        return await self.redis.incr(self.id_counter_key)

    async def create_context(
        self,
        context_number: int,
        main_word: str,
        related_words: List[str],
        context_tip: Optional[str] = None
    ) -> dict:
        new_id = await self.get_next_id()
        context = new_game_context(
            context_id=new_id,
            context_number=context_number,
            main_word=main_word,
            related_words=related_words,
            context_tip=context_tip
        )
        await self.redis.json().set(
            name=self._get_key(new_id),
            path=JsonPath.root_path(),
            obj=context,
        )
        return context

    async def get_context(self, context_id: int) -> Optional[dict]:
        result = await self.redis.json().get(self._get_key(context_id))
        # redis-py às vezes devolve lista quando o path é root — compat
        if isinstance(result, list):
            return result[0] if result else None
        return result

    async def context_exists(self, context_id: int) -> bool:
        return bool(await self.redis.exists(self._get_key(context_id)))

    @staticmethod
    def _escape_text(q: str) -> str:
        """
        Escapa caracteres especiais do RediSearch para busca por frase exata.
        Evita regex; faz substituição direta para não gerar 'nested set'.
        """
        if not q:
            return ""
        specials = set('\\-[]{}()*+?|^"~:')  # incluir ':' também
        out = []
        for ch in q:
            out.append("\\" + ch if ch in specials else ch)
        return "".join(out)

    async def _list_context_keys(self, main_word: Optional[str] = None, limit: int = 0) -> List[str]:
        """
        Usa FT.SEARCH no índice JSON para listar as KEYS dos contextos.
        main_word é consultado como frase exata com DIALECT 2.
        """
        limit = limit if (limit > 0) else 10_000
        query = "*"
        if main_word:
            w = self._escape_text(main_word)
            query = f'@main_word:"{w}"'

        # NOCONTENT retorna só as keys (doc ids)
        results = await self.redis.execute_command(
            "FT.SEARCH", self.index_name, query,
            "NOCONTENT", "LIMIT", 0, limit,
            "DIALECT", 2
        )
        return [] if not results else results[1:]

    async def list_contexts(self, main_word: Optional[str] = None, limit: int = 0) -> List[dict]:
        """
        Devolve os documentos JSON dos contextos (opcional: filtrados por main_word).
        """
        context_keys = await self._list_context_keys(main_word, limit)
        if not context_keys:
            return []

        pipe = self.redis.pipeline()
        for key in context_keys:
            pipe.json().get(key)
        raw = await pipe.execute()

        # ⚠️ Protege contra None e retornos como lista no root
        out: List[dict] = []
        for v in raw:
            if isinstance(v, list):
                v = v[0] if v else None
            if isinstance(v, dict):
                out.append(v)
        return out

    async def list_available_words(self) -> List[str]:
        """Lista todas as main_word distintas usando FT.AGGREGATE."""
        redis = self.redis
        try:
            resp = await redis.execute_command(
                "FT.AGGREGATE",
                self.index_name,
                "*",
                "GROUPBY", "1", "@main_word",
                "REDUCE", "COUNT", "0", "AS", "count",
            )
            palavras: List[str] = []
            if isinstance(resp, (list, tuple)) and len(resp) >= 1:
                for row in resp[1:]:
                    d = {}
                    for i in range(0, len(row), 2):
                        k = row[i];
                        v = row[i + 1] if i + 1 < len(row) else None
                        if isinstance(k, (bytes, bytearray)): k = k.decode()
                        if isinstance(v, (bytes, bytearray)): v = v.decode()
                        d[k] = v
                    mw = d.get("main_word")
                    if mw: palavras.append(mw)
            return palavras
        except Exception as e:
            logging.error(f"Falha ao listar palavras via FT.AGGREGATE: {e}")
            return []

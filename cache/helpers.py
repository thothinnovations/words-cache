import logging
from datetime import datetime
from typing import Any, List, Tuple,Dict

import pytz
from redis.asyncio.client import Pipeline
from redis.commands.search.index_definition import IndexType, IndexDefinition


def tz_now() -> datetime:
    """Return the current time, timezone-aware (UTC)."""
    return datetime.now(pytz.utc)


async def pipeline_redis_calls(pipe: Pipeline, keys: list, path=".", call="JSON.GET") -> List[Any]:
    """Pipeline redis calls and return the results."""
    for key in keys:
        pipe.execute_command(call, key, path)
    return await pipe.execute()


async def create_redis_search_index(
        db: 'AntonymsContextDb',  # Use forward reference for type hint
        schema: Tuple,
        name: str,
        raise_err: bool = True,
        reset: bool = False,
        index_type: IndexType = IndexType.JSON
) -> None:
    """Creates a RediSearch index."""
    log_msg = f"Create Redis search index ({name}):"
    try:
        if reset:
            await drop_redis_search_index(db, name)

        # Note: The type hint for db.redis is redis.asyncio.Redis
        await db.redis.ft(f"idx:{name}").create_index(
            schema,
            definition=IndexDefinition(
                prefix=[f"{name}:"],  # Index keys starting with `prefix:`
                index_type=index_type  # Specify if the key is `JSON` or `HASH`
            )
        )
        logging.info(f"{log_msg} CREATED!")
    except Exception as e:
        error_msg = f"{log_msg} {e}"
        if "Index already exists" in str(e):
             logging.info(error_msg)
             return
        if raise_err:
            logging.error(error_msg)
            raise e
        logging.warning(error_msg)


async def drop_redis_search_index(db: 'AntonymsContextDb', name: str) -> None:
    """Drops a RediSearch index."""
    log_msg = f"Remove Redis search index ({name})"
    logging.info(f"{log_msg}...")
    await db.redis.ft(f"idx:{name}").dropindex(delete_documents=False)
    logging.info(f"{log_msg}: REMOVED")


def calcular_pontuacao_rodada(
    palavra_principal: str,
    resposta_jogador: str,
    tempo_em_segundos: int,
    contexto_enviado: Dict[str, Any]
) -> int:
    """
    Calcula a pontuação de uma rodada.

    - Se a resposta não estiver entre os related_words, retorna 0.
    - Caso válido, pontuação = 1500 + (500 - tempo) + int(1000/(posicao+1)).
    """
    related = contexto_enviado.get("related_words", [])
    # Verifica acerto e posição
    try:
        posicao = related.index(resposta_jogador)
    except ValueError:
        return 0

    pontos_base = 1500
    pontos_tempo = max(0, 500 - tempo_em_segundos)
    pontos_antonimo = 1000 / (posicao + 1)
    return pontos_base + pontos_tempo + int(pontos_antonimo)
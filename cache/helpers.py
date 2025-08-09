import logging
from datetime import datetime
from typing import Any, List, Tuple, Dict, Optional

import pytz
from redis.asyncio.client import Pipeline
from redis.commands.search.index_definition import IndexType, IndexDefinition



PALAVRA_TOP_SCORE = 1000
TEMPO_MAX = 500
TOLERANCIA_S = 3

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


def calcular_pontuacao_rodada(resposta_correta: bool, tempo_em_segundos: int, posicao_sinonimo: int, _ctx=None) -> int:
    """
    - Errando: 0
    - Palavra: 1500 se k==1; senão round(1000/k)
    - Tempo: começa em 500; após 3s, perde 1 por segundo até 0
      => pontos_tempo = max(0, 500 - max(0, t - 3))
    Máximo por rodada: 1500 + 500 = 2000
    """
    if not resposta_correta or posicao_sinonimo < 0:
        return 0

    k = max(1, posicao_sinonimo + 1)

    # pontos da palavra
    pontos_palavra = PALAVRA_TOP_SCORE if k == 1 else round(1000 / k)

    # pontos de tempo
    atraso = max(0, int(tempo_em_segundos) - TOLERANCIA_S)
    pontos_tempo = max(0, TEMPO_MAX - atraso)

    return int(pontos_palavra + pontos_tempo)
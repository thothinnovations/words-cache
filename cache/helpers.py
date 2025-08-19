import logging
from datetime import datetime
from typing import Tuple, TYPE_CHECKING, Any, List

import pytz
from redis.asyncio.client import Pipeline
from redis.commands.search.index_definition import IndexDefinition, IndexType

# Importação para resolver a referência de tipo circular
if TYPE_CHECKING:
    from cache.client import AntonymsContextDb

# --- CONSTANTES DE PONTUAÇÃO ---
PONTOS_MAX_PALAVRA = 1000
PONTOS_MIN_PALAVRA = 100
TEMPO_MAX_PONTOS = 500
TOLERANCIA_SEGUNDOS = 3


def tz_now() -> datetime:
    """Retorna a hora atual com fuso horário (UTC)."""
    return datetime.now(pytz.utc)


def calcular_pontos_tempo(tempo_em_segundos: int) -> int:
    """
    Calcula os pontos APENAS de tempo.
    Começa em 500; após 3s de tolerância, perde 1 ponto por segundo.
    """
    atraso = max(0, int(tempo_em_segundos) - TOLERANCIA_SEGUNDOS)
    return max(0, TEMPO_MAX_PONTOS - atraso)


def calcular_pontos_palavra_pa(posicao_sinonimo: int, total_de_respostas: int) -> int:
    """
    Calcula os pontos da palavra usando uma PROGRESSÃO ARITMÉTICA DINÂMICA.
    A penalidade é calculada com base no número total de respostas possíveis.
    """
    if posicao_sinonimo < 0:
        return 0

    if total_de_respostas <= 1:
        return PONTOS_MAX_PALAVRA

    penalidade_dinamica = (PONTOS_MAX_PALAVRA - PONTOS_MIN_PALAVRA) / (total_de_respostas - 1)
    pontos = PONTOS_MAX_PALAVRA - (posicao_sinonimo * penalidade_dinamica)

    return round(max(PONTOS_MIN_PALAVRA, pontos))


async def pipeline_redis_calls(pipe: Pipeline, keys: list, path=".", call="JSON.GET") -> List[Any]:
    """Executa chamadas Redis em pipeline e retorna os resultados."""
    for key in keys:
        pipe.execute_command(call, key, path)
    return await pipe.execute()



# --- Funções de setup do Redis ---

async def create_redis_search_index(
        db: 'AntonymsContextDb',
        schema: Tuple,
        name: str,
        raise_err: bool = True,
        reset: bool = False,
        index_type: IndexType = IndexType.JSON
) -> None:
    """Cria um índice do RediSearch."""
    log_msg = f"Create Redis search index ({name}):"
    try:
        if reset:
            await drop_redis_search_index(db, name)

        await db.redis.ft(f"idx:{name}").create_index(
            schema,
            definition=IndexDefinition(
                prefix=[f"{name}:"],
                index_type=index_type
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
    """Remove um índice do RediSearch."""
    log_msg = f"Remove Redis search index ({name})"
    logging.info(f"{log_msg}...")
    await db.redis.ft(f"idx:{name}").dropindex(delete_documents=False)
    logging.info(f"{log_msg}: REMOVED")
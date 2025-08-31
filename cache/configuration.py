import logging
from typing import Tuple, TYPE_CHECKING

from redis.commands.search.field import TagField, NumericField
from redis.commands.search.index_definition import IndexType, IndexDefinition

if TYPE_CHECKING:
    from .client import GameContextDb


async def set_notify_KEA(db: 'GameContextDb') -> None:
    """Ativa notificações (opcional)"""
    await db.redis.config_set("notify-keyspace-events", "KEA")


async def set_max_search_results(db: 'GameContextDb') -> None:
    """
    Configura o limite máximo de resultados do RediSearch (MAXSEARCHRESULTS).
    O padrão é 10.000; este métudo aumenta para 90.000.
    """
    new_limit = 90_000
    log_msg = f"Setting RediSearch MAXSEARCHRESULTS to {new_limit}"
    logging.info(f"{log_msg}...")
    try:
        # Usa o comando FT.CONFIG SET para alterar a configuração em tempo de execução
        await db.redis.execute_command(
            "FT.CONFIG", "SET", "MAXSEARCHRESULTS", str(new_limit)
        )
        logging.info(f"{log_msg}: SUCCESS")
    except Exception as e:
        logging.error(f"{log_msg}: FAILED - {e}")
        raise e


async def set_max_aggregate_results(db: 'GameContextDb') -> None:
    """
    Configura o limite máximo de resultados do RediSearch (MAXAGGREGATERESULTS).
    O padrão é 10.000; este métudo aumenta para 90.000.
    """
    new_limit = 90_000
    log_msg = f"Setting RediSearch MAXAGGREGATERESULTS to {new_limit}"
    logging.info(f"{log_msg}...")
    try:
        # Usa o comando FT.CONFIG SET para alterar a configuração em tempo de execução
        await db.redis.execute_command(
            "FT.CONFIG", "SET", "MAXAGGREGATERESULTS", str(new_limit)
        )
        logging.info(f"{log_msg}: SUCCESS")
    except Exception as e:
        logging.error(f"{log_msg}: FAILED - {e}")
        raise e


async def create_game_context_index(
        db: 'GameContextDb',
        raise_err: bool = False,
        reset: bool = False
) -> None:
    """
    Cria o índice RediSearch para JSON:
      - @main_word (Tag)
      - @context_number (Numeric)
      - @udate_created (Numeric)
    Prefixo = db.prefix  (antonyms_context:  /  synonyms:)
    """
    schema: Tuple = (
        TagField("$.main_word", as_name="main_word"),
        NumericField("$.context_number", as_name="context_number"),
        NumericField("$.udate_created", as_name="udate_created"),
    )
    await _create_redis_search_index(
        db,
        schema,
        name=db.prefix,
        raise_err=raise_err,
        reset=reset
    )


async def _create_redis_search_index(
        db: 'GameContextDb',
        schema: Tuple,
        name: str,
        raise_err: bool = True,
        reset: bool = False,
        index_type: IndexType = IndexType.JSON
) -> None:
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


async def drop_redis_search_index(db: 'GameContextDb', name: str) -> None:
    log_msg = f"Remove Redis search index ({name})"
    logging.info(f"{log_msg}...")
    await db.redis.ft(f"idx:{name}").dropindex(delete_documents=False)
    logging.info(f"{log_msg}: REMOVED")
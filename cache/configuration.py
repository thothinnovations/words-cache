from typing import Tuple, TYPE_CHECKING
from redis.commands.search.field import TagField, NumericField
from .helpers import create_redis_search_index

if TYPE_CHECKING:
    from .client import GameContextDb


async def set_notify_KEA(db: 'GameContextDb') -> None:
    """Ativa notificações (opcional)"""
    await db.redis.config_set("notify-keyspace-events", "KEA")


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
    await create_redis_search_index(
        db,
        schema,
        name=db.prefix,
        raise_err=raise_err,
        reset=reset
    )

import logging
import os
from typing import Optional, List, Set

from cache import GameContextDb
from cache.configuration import create_game_context_index, set_notify_KEA, set_max_search_results, \
    set_max_aggregate_results

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


# start environment configuration =====================================================================================

def get_env_var(var_name: str, allow_blank=False) -> str:
    value = os.getenv(var_name)
    if value is None:
        if allow_blank:
            return ""
        raise ValueError(f"{var_name} environment variable not set")
    return value


# Load all environment variables
SECRET_KEY = get_env_var("SECRET_KEY")
GAME = get_env_var("GAME")
REVIEW_KEY_REDIS_SUFFIX = get_env_var("REVIEW_KEY_REDIS")
HTTP_ROOTPATH = get_env_var("HTTP_ROOTPATH", allow_blank=True)
GAME_TITLE = get_env_var("GAME_TITLE")

# Construct dynamic keys
LB_KEY = f"leaderboard:{GAME}:global"
REVIEW_KEY_REDIS = f"game:{REVIEW_KEY_REDIS_SUFFIX}"

PONTOS_MAX_PALAVRA = 1000
PONTOS_MIN_PALAVRA = 100
TEMPO_MAX_PONTOS = 500
TOLERANCIA_SEGUNDOS = 3

# END environment configuration =====================================================================================


db: Optional[GameContextDb] = GameContextDb(game_mode=GAME)
dicionario: List[str] = []
reported_context_ids: Set[int] = set()


async def setup_game_cache():
    global dicionario, reported_context_ids

    await set_notify_KEA(db)
    await set_max_search_results(db)
    await set_max_aggregate_results(db)
    await create_game_context_index(db, reset=False)

    # Fetch reported context IDs from Redis
    raw_ids = await db.redis.smembers(REVIEW_KEY_REDIS)
    reported_context_ids = {int(x) for x in raw_ids}

    dicionario_completo = await db.list_available_words()
    palavras_reportadas = set()
    for context_id in reported_context_ids:
        ctx = await db.get_context(context_id)
        if ctx and ctx.get("main_word"):
            palavras_reportadas.add(ctx["main_word"])

    dicionario[:] = [p for p in dicionario_completo if p not in palavras_reportadas]
    logging.info(f"{len(dicionario)} palavras disponíveis para o {GAME_TITLE}.")
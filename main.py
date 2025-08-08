import asyncio
import logging
import random
from typing import Dict, Any, List, Optional

from cache.client import AntonymsContextDb
from cache.configuration import create_antonyms_context_index
from redis.commands.json.path import Path as JsonPath

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

async def obter_palavra_aleatoria_do_redis(
    db: AntonymsContextDb,
    chave_used_set: str,
    max_tentativas: int = 100
) -> Optional[Dict[str, Any]]:
    """
    Sorteia um contexto de antônimos no Redis que ainda não foi usado na partida.
    Retorna um dict com 'main_word' e 'contexts' (lista de dicionários completos).
    """
    # 1) Obter todas as chaves de contexto
    cursor = 0
    all_keys: List[str] = []
    while True:
        cursor, keys = await db.redis.scan(cursor=cursor, match="antonyms_context:*", count=100)
        all_keys.extend(keys)
        if cursor == 0:
            break

    if not all_keys:
        return None

    tentativa = 0
    while tentativa < max_tentativas:
        tentativa += 1
        key = random.choice(all_keys)
        contexto = await db.redis.json().get(key)
        if not contexto:
            continue
        main_word = contexto.get("main_word")
        if not main_word:
            continue
        # Se já usado nesta partida, pula
        if await db.redis.sismember(chave_used_set, main_word):
            continue
        # Busca todos os contextos disponíveis para esta palavra
        contexts = await db.list_antonyms_contexts(main_word=main_word)
        if not contexts:
            continue
        # Registra como usada e retorna
        await db.redis.sadd(chave_used_set, main_word)
        return {"main_word": main_word, "contexts": contexts}

    return None

async def carregar_dicionario(caminho: str = "lexico.txt") -> List[str]:
    """
    Carrega palavras de um arquivo texto, uma por linha.
    """
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            return [l.strip().lower() for l in f if l.strip()]
    except FileNotFoundError:
        logging.error(f"Arquivo '{caminho}' não encontrado.")
        return []

if __name__ == "__main__":
    pass
import asyncio
import logging
import random
from typing import List, Optional

from cache.client import AntonymsContextDb
from cache.configuration import create_antonyms_context_index, set_notify_KEA
from scraper.functions import scrape_antonyms_find

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


async def start_db():
    """Initializes the database client and sets up the search index."""
    logging.info("Starting server setup...")
    db = AntonymsContextDb()
    await set_notify_KEA(db)
    await create_antonyms_context_index(db, reset=False)
    logging.info("Server setup complete.")
    return db


def carregar_dicionario(caminho: str = 'lexico.txt') -> List[str]:
    """Carrega as palavras do arquivo 'lexico.txt' em uma lista."""
    try:
        with open(caminho, 'r', encoding='utf-8') as f:
            return [linha.strip().lower() for linha in f if linha.strip()]
    except FileNotFoundError:
        logging.error(f"Erro: Arquivo '{caminho}' não encontrado.")
        return []


async def obter_palavra_com_contexto(db: AntonymsContextDb, dicionario: List[str], palavras_usadas: set) -> Optional[
    str]:
    """
    Sorteia uma palavra do dicionário. Se a página de antônimos não existir,
    sorteia outra. Retorna a palavra se encontrar um contexto válido.
    """
    max_tentativas = 100  # Evita loops infinitos

    for _ in range(max_tentativas):
        palavra_sorteada = random.choice(dicionario)

        # Ignora palavras já usadas na partida.
        if palavra_sorteada in palavras_usadas:
            continue

        # Verifica se a palavra já está no cache Redis
        contexts_from_cache = await db.list_antonyms_contexts(main_word=palavra_sorteada)
        if contexts_from_cache:
            logging.info(f"Palavra '{palavra_sorteada}' já está no cache. Usando.")
            return palavra_sorteada

        # Se não estiver no cache, tenta raspar a web
        URL = f"https://www.antonimos.com.br/{palavra_sorteada}"
        HEADERS = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        }

        # logging.info(f"Verificando a palavra '{palavra_sorteada}' na web...")
        try:
            scraped_data = scrape_antonyms_find(URL, headers=HEADERS)
        except Exception:
            # Falhou a raspagem? sorteia outra palavra.
            continue

        if not scraped_data:
            continue

            # salva no Redis
        for data in scraped_data:
            await db.create_antonyms_context(
                context_number=data["context_number"],
                main_word=palavra_sorteada,
                related_words=data["related_words"],
                context_tip=data["context_tip"],
            )

        return palavra_sorteada

    return None  # Retorna None se não encontrar uma palavra válida


async def main():
    """Função principal para gerar as 12 palavras da partida."""

    dicionario = carregar_dicionario()
    if not dicionario:
        return


    db = await start_db()


    partida = []
    palavras_usadas = set()
    num_rodadas = 12

    logging.info(f"\nGerando partida com {num_rodadas} rodadas...")
    for rodada in range(num_rodadas):
        palavra_principal = await obter_palavra_com_contexto(db, dicionario, palavras_usadas)

        if palavra_principal:
            partida.append(palavra_principal)
            palavras_usadas.add(palavra_principal)
            logging.info(f"Rodada {rodada + 1}: Palavra principal definida como '{palavra_principal}'.")

        else:
            logging.error(f"Não foi possível gerar uma palavra para a rodada {rodada + 1} após várias tentativas.")
            break

    logging.info("\n--- Partida Gerada ---")
    for i, palavra in enumerate(partida):
        logging.info(f"Rodada {i + 1}: {palavra}")

    await db.redis.close()

    logging.info("Script finalizado. Conexão com o Redis fechada.")


if __name__ == "__main__":
    asyncio.run(main())
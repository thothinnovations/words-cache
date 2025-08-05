import asyncio
import logging
#E
from cache.client import AntonymsContextDb
from cache.configuration import create_antonyms_context_index, set_notify_KEA
from scraper.functions import  scrape_antonyms_find, save_antonyms_csv

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


async def start_db():
    """Initializes the database client and sets up the search index."""
    logging.info("Starting server setup...")
    db = AntonymsContextDb()
    # await set_notify_KEA(db)
    await create_antonyms_context_index(db, reset=False)
    logging.info("Server setup complete.")
    return db


async def main():
    """Main function to run demonstration."""
    # --- Configuration ---
    # A URL da página que queremos raspar.
    URL = "https://www.antonimos.com.br/vencido/"

    # Extrair a 'main_word' da URL para usar ao salvar no Redis.
    main_word = URL.strip("/").split("/")[-1]

    # É uma boa prática enviar cabeçalhos para imitar uma visita real do navegador.
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    }

    # Inicializa a conexão com o Redis e o índice de pesquisa.
    db = await start_db()

    # Raspa os dados da URL.
    scraped_data = scrape_antonyms_find(URL, headers=HEADERS)
    logging.info(f"Dados raspados: {len(scraped_data)} contextos encontrados.")

    # Itera sobre os dados raspados e os salva no Redis.
    for data in scraped_data:
        try:
            context = await db.create_antonyms_context(
                context_number=data["context_number"],
                main_word=main_word,
                related_words=data["related_words"],
                context_tip=data["context_tip"]
            )
            logging.info(f"Contexto salvo no Redis: {context['antonyms_context_id']}")
        except Exception as e:
            logging.error(f"Erro ao salvar contexto no Redis: {e}")

    logging.info("Dados raspados e salvos no Redis com sucesso.")

    # Exemplo para verificar se os dados foram salvos corretamente
    logging.info(f"\nListando todos os contextos para '{main_word}':")
    contexts = await db.list_antonyms_contexts(main_word=main_word)
    for ctx in contexts:
        logging.info(f"Encontrado: {ctx}")

    await db.redis.close()
    logging.info("Script finalizado. Conexão com o Redis fechada.")



if __name__ == "__main__":
    asyncio.run(main())
import httpx
import re
from typing import List, Dict, Any, Optional
from bs4 import BeautifulSoup


async def scrape_antonyms_find(url: str, headers: dict | None = None) -> Optional[List[Dict[str, Any]]]:
    """
    Raspa a página de antônimos de uma URL e retorna uma lista de dicionários,
    onde cada um representa um contexto de antônimos.

    Args:
        url (str): A URL da página a ser raspada.
        headers (dict, opcional): Cabeçalhos HTTP para a requisição.

    Returns:
        Optional[List[Dict[str, Any]]]: Uma lista de dicionários com os contextos,
                                         ou None se a página não for encontrada.
    """
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, headers=headers, timeout=10)
            response.raise_for_status()
        except httpx.HTTPError:
            return None

    soup = BeautifulSoup(response.text, "lxml")

    blocks = soup.find_all("div", class_="content-detail")

    results = []
    for block in blocks:
        tip_tag = block.find("div", class_="content-detail--subtitle")
        context_tip = None
        if tip_tag and tip_tag.text:
            context_tip = re.sub(r":\s*$", "", tip_tag.text.strip())

        p_list = block.find("p", class_="ant-list")
        if not p_list:
            continue

        word_tags = p_list.find_all(["a", "span"])
        words = [
            re.sub(r"[.,;]\s*$", "", w.get_text(strip=True)).lower()
            for w in word_tags
            if w.get_text(strip=True)
        ]

        # A sua versão do scraper extrai um número de contexto.
        num_tag = block.find("em", class_="ant-number")
        context_number = int(num_tag.text.strip()) if num_tag else 0

        if words:
            results.append(
                {
                    "context_number": context_number,
                    "main_word": url.strip("/").split("/")[-1],
                    "context_tip": context_tip,
                    "related_words": words,
                }
            )

    return results if results else None
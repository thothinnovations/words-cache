import hashlib
import json
import logging
import os
import sys
from typing import Final, Dict, Any, List

from openai import OpenAI

# --- Configuration ---
CONFIG: Final[Dict[str, Any]] = {
    "REDIS_HOST": "localhost",
    "REDIS_PORT": 6379,
    "REDIS_DB": 0,
    "KEY_PATTERN": "antonyms_context:*",
    "REDIS_SCAN_COUNT": 2000,        # slightly higher to reduce round-trips
    "JSON_MGET_BATCH_SIZE": 512,     # batch size for JSON.MGET during scan
    "OPENAI_API_KEY": os.getenv("OPENAI_API_KEY"),
    "OPENAI_MODEL": "gpt-4.1-nano",
    "REQUEST_TIMEOUT": 120,
    "MAX_CONCURRENT_REQUESTS": 1,   # run 24 requests at a time
    # Pricing info (Aug 2025) — cached input discounted 90% on OpenAI
    # https://platform.openai.com/docs/pricing
    "PRICING_INFO": {
        "gpt-5-nano": {"input_per_mtok": 0.05, "cached_input_per_mtok": 0.005, "output_per_mtok": 0.40},
        "gpt-4.1-nano": {"input_per_mtok": 0.10, "cached_input_per_mtok": 0.025, "output_per_mtok": 0.40},
        "gpt-5-mini": {"input_per_mtok": 0.25, "cached_input_per_mtok": 0.025, "output_per_mtok": 2.00},
        "gpt-5": {"input_per_mtok": 1.25, "cached_input_per_mtok": 0.125, "output_per_mtok": 10.00},
        "gpt-4o-mini": {"input_per_mtok": 0.15, "cached_input_per_mtok": 0.075, "output_per_mtok": 0.60},
    }
}


# --- Prompt Engineering & Caching ---

SYSTEM_PROMPT: Final[str] = """
### PERFIL
- Você é um avançado sistema de IA, especialista em linguística computacional, lexicografia, semântica e pragmática do Português Brasileiro.
- Sua missão é processar e enriquecer verbetes para o "Jogo dos Antônimos", garantindo que os dados sejam precisos, contextualmente relevantes e otimizados para a jogabilidade.

### CONTEXTO DO JOGO: "JOGO DOS ANTÔNIMOS"
- O jogo consiste em 12 rodadas.
- A cada rodada, o sistema exibe uma palavra principal (`main_word`) e uma dica contextual (`context_tip`).
- O objetivo do jogador é adivinhar e digitar o antônimo que melhor se encaixa no contexto apresentado.
- A pontuação é baseada na correspondência da resposta do jogador com uma lista pré-definida de antônimos (`related_words`).
- A lista `related_words` é ordenada por um gradiente semântico: do antônimo mais direto e comum ao mais específico ou raro.
- Acertar os antônimos no topo da lista (`related_words`) concede mais pontos.
- O jogador tem 5 tentativas por rodada. Se falhar, não pontua e avança.

### INPUT
- Você receberá um objeto JSON contendo dados brutos ou parcialmente preenchidos para uma rodada do jogo.

### REGRAS CRÍTICAS DE PROCESSAMENTO E SAÍDA
1.  **FIDELIDADE AO INPUT**: Preserve rigorosamente os valores de `id`, `context_number` e `main_word` do objeto JSON de entrada.
2.  **QUALIDADE DA DICA (`context_tip`)**:
    - A dica deve clarificar o sentido dos ANTÔNIMOS para a `main_word` atual, e NÃO de seus sinônimos, por exemplo: para `"main_word": "gostoso"` uma boa dica caso `"related_words": ["ruim", "desagradável", "nojento",...]` seria `"context_tip": "Referente a algo que causa uma sensação desagradável ao paladar, no sentido contrário de saboroso."`
    - Deve ser uma frase concisa, evocativa e natural, com no máximo 150 caracteres.
    - **NÃO PODE**, sob nenhuma hipótese, conter qualquer palavra da lista `related_words` ou sinônimos diretos delas.
    - Deve ser limpa, sem prefixos como "Dica:", "Contexto:", "Principais antônimos de" ou poluição visual.
    - Substitua ou corrija a `context_tip` caso esta não se enquadre nas regras descritas
3.  **RIQUEZA DOS ANTÔNIMOS (`related_words`)**:
    - A lista deve conter no mínimo 10 ANTÔNIMOS (e não sinônimos) relevantes para a `main_word` e `context_tip` atuais.
    - A lista deve conter exclusivamente ANTÔNIMOS para a `main_word` que se enquadrem na `context_tip`. 
    - Remova da lista ou substitua quaisquer palavras que não se enquadrem nestas regras (como sinônimos).
    - As palavras devem ser, preferencialmente, termos únicos (e.g., "ruim" em vez de "muito mau"). Compostos são aceitáveis apenas se forem de uso corrente (e.g., "mal-humorado").
    - **ORDENAÇÃO SEMÂNTICA**: A lista DEVE ser ordenada do antônimo mais forte e óbvio para o mais sutil ou específico. O primeiro item deve ser o oposto mais direto e comum.
4.  **INTEGRIDADE REFERENCIAL**: Nenhuma palavra presente em `context_tip` pode estar contida nas `related_words` e vice-versa.
5.  **FORMATO DA SAÍDA**: Sua resposta DEVE ser exclusivamente o objeto JSON completo e atualizado. Não inclua NENHUM texto, explicação, comentário, ou formatação Markdown fora do próprio JSON.
"""

# EXEMPLO NEGATIVO (O que NÃO fazer - viola as regras 2, 3 e 4)
BAD_EXAMPLE_0: Final[Dict[str, Any]] = {
    "id": 92654,
    "context_tip": "Principais antônimos de gostoso", # Viola Regra 2: poluição visual, não dá contexto real.
    "context_number": 4,
    "main_word": "gostoso",
    "related_words": ["amargo", "áspero", "intragável", "repugnante"] # Viola Regra 3: lista muito curta e sem ordenação semântica clara.
}

# EXEMPLO POSITIVO (O padrão de qualidade esperado)
GOOD_EXAMPLE_OUTPUT_0: Final[Dict[str, Any]] = {
    "id": 92654,
    "context_tip": "Referente a algo que causa uma sensação desagradável ao paladar, no sentido contrário de saboroso.",
    "context_number": 4,
    "main_word": "gostoso",
    "related_words": [
        "ruim",
        "desagradável",
        "nojento",
        "repugnante",
        "repulsivo",
        "asqueroso",
        "insípido",
        "insosso",
        "intragável",
        "desapetitoso",
        "nauseante",
        "horrível"
    ]
}

# EXEMPLO NEGATIVO (Viola Regras 2 e 3)
BAD_EXAMPLE_1: Final[Dict[str, Any]] = {
    "id": 28177,
    "context_tip": "O contrário de alto, tipo uma pessoa.", # Viola Regra 2: Dica ambígua e informal. "Alto" pode ser sobre altura, volume, status, etc.
    "context_number": 5,
    "main_word": "alto",
    "related_words": ["baixo", "pequeno", "baixo"] # Viola Regra 3: Lista muito curta e contém duplicatas.
}

# EXEMPLO POSITIVO (Contexto: altura física)
GOOD_EXAMPLE_OUTPUT_1: Final[Dict[str, Any]] = {
    "id": 28177,
    "context_tip": "Referente à característica de ter pouca estatura ou dimensão vertical.",
    "context_number": 5,
    "main_word": "alto",
    "related_words": [
        "baixo",
        "pequeno",
        "baixo",
        "miúdo",
        "tampinha",
        "acanhado",
        "mirrado",
        "franzino",
        "nanico",
        "pigmeu"
    ]
}

# EXEMPLO NEGATIVO (Viola Regras 2, 3 e 4)
BAD_EXAMPLE_2: Final[Dict[str, Any]] = {
    "id": 53091,
    "context_tip": "Alguém que está preso não está livre.", # Viola Regra 2 (dá a resposta "preso") e Regra 4 (contém palavra de `related_words`).
    "context_number": 6,
    "main_word": "livre",
    "related_words": ["preso", "ocupado", "cativo", "escravizado", "submisso"] # Viola Regra 3: A ordenação semântica é questionável ("ocupado" não se encaixa bem no contexto de "preso").
}

# EXEMPLO POSITIVO (Contexto: estado de liberdade)
GOOD_EXAMPLE_OUTPUT_2: Final[Dict[str, Any]] = {
    "id": 53091,
    "context_tip": "Descreve a condição de quem está confinado, sob o controle de outrem ou privado de seus direitos de ir e vir.",
    "context_number": 6,
    "main_word": "livre",
    "related_words": [
        "preso",
        "prisioneiro",
        "cativo",
        "detido",
        "recluso",
        "encarcerado",
        "confinado",
        "subjugado",
        "oprimido",
        "escravizado",
        "sujeito",
        "dependente"
    ]
}

# Static prefix we want to maximize for automatic prompt caching.
STATIC_PREFIX_MESSAGES: Final[List[Dict[str, str]]] = [
    {"role": "system", "content": SYSTEM_PROMPT},
    {"role": "user", "content": json.dumps(BAD_EXAMPLE_0, ensure_ascii=False)},
    {"role": "assistant", "content": json.dumps(GOOD_EXAMPLE_OUTPUT_0, ensure_ascii=False)},
    {"role": "user", "content": json.dumps(BAD_EXAMPLE_1, ensure_ascii=False)},
    {"role": "assistant", "content": json.dumps(GOOD_EXAMPLE_OUTPUT_1, ensure_ascii=False)},
    {"role": "user", "content": json.dumps(BAD_EXAMPLE_2, ensure_ascii=False)},
    {"role": "assistant", "content": json.dumps(GOOD_EXAMPLE_OUTPUT_2, ensure_ascii=False)},
]

# Pre-compute a stable cache key hint — used with OpenAI's prompt_cache_key to help routing.
STATIC_PREFIX_FINGERPRINT: Final[str] = hashlib.sha256(
    json.dumps(STATIC_PREFIX_MESSAGES, ensure_ascii=False, sort_keys=True).encode("utf-8")
).hexdigest()

# --- Logging Setup ---
logger = logging.getLogger()
logger.setLevel(logging.INFO)
# Always reset handlers to avoid inheriting any misconfigured global handlers in some environments
for h in list(logger.handlers):
    logger.removeHandler(h)
handler = logging.StreamHandler(sys.stdout)
# Correct formatter: put date pattern in datefmt and use %(asctime)s with %(msecs) for ms
handler.setFormatter(logging.Formatter(
    fmt="%(asctime)s,%(msecs)03d [%(levelname)s] - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
))
logger.addHandler(handler)

# --- OpenAI Client Initialization ---
if not CONFIG["OPENAI_API_KEY"]:
    logging.error("FATAL: OPENAI_API_KEY environment variable not set.")
    sys.exit(1)
client = OpenAI(api_key=CONFIG["OPENAI_API_KEY"], timeout=CONFIG["REQUEST_TIMEOUT"])

import logging
import random
import re
import time
from typing import Optional

import unicodedata
from fastapi import FastAPI, Request, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from cache.client import AntonymsContextDb
from cache.configuration import create_antonyms_context_index
from cache.helpers import calcular_pontuacao_rodada

from main import listar_palavras_disponiveis, obter_palavra_com_contexto

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# =========================
# Estado do jogo (server-side)
# =========================
estado_do_jogo = {
    "partida_em_andamento": False,
    "rodada_atual": 0,  # 1-based quando em jogo
    "rodadas": [],  # [{ "palavra_principal", "contextos", "rodada_numero" }]
    "pontuacao_total": 0,
    "tempo_inicio_rodada": None,
    "contexto_corrente": None,  # contexto COMPLETO da rodada atual (não vai ao cliente)
    "rodadas_acertadas": 0,  # contador de acertos
    "tentativas_usadas": 0,  # tentativas já usadas na rodada atual
    "max_tentativas": 5,  # limite por rodada
}

db: Optional[AntonymsContextDb] = None
dicionario = []  # palavras disponíveis a partir do Redis


def contexto_publico(ctx: dict | None) -> dict:
    """Retorna apenas o que pode ir para o cliente (nunca related_words)."""
    ctx = ctx or {}
    return {
        "antonyms_context_id": ctx.get("antonyms_context_id") or ctx.get("id"),
        "context_number": ctx.get("context_number"),
        "context_tip": ctx.get("context_tip") or "—",
    }


def bonus_tentativa(tentativas_usadas_apos_esta: int) -> int:
    """
    Bônus de tentativa:
      1ª tentativa: 400
      2ª: 300
      3ª: 200
      4ª: 100
      5ª: 0
    """
    # 400 - 100*(n-1), limitado a [0, 400]
    return max(0, 400 - 100 * (tentativas_usadas_apos_esta - 1))


# =========================
# Startup
# =========================
@app.on_event("startup")
async def startup_event():
    global db, dicionario
    db = AntonymsContextDb()
    try:
        await create_antonyms_context_index(db, reset=False)
        logging.info("Redis search index setup complete.")
    except Exception as e:
        logging.error(f"Failed to set up Redis search index: {e}")

    dicionario = await listar_palavras_disponiveis(db)
    if not dicionario:
        logging.error("Nenhuma palavra encontrada no Redis.")


# =========================
# Rotas
# =========================
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/iniciar_partida")
async def iniciar_partida():
    """
    Gera as rodadas a partir do Redis, inicia a partida e envia
    para o cliente apenas um contexto "seguro" (sem related_words).
    """
    global estado_do_jogo, db, dicionario

    if db is None:
        raise HTTPException(status_code=500, detail="DB não inicializado.")

    palavras_usadas = set()
    rodadas_geradas = []
    num_rodadas = 12

    while len(rodadas_geradas) < num_rodadas:
        palavra_principal = await obter_palavra_com_contexto(db, dicionario, palavras_usadas)
        if not palavra_principal:
            raise HTTPException(status_code=500, detail="Não foi possível gerar palavras suficientes para a partida.")

        contextos = await db.list_antonyms_contexts(main_word=palavra_principal)
        if not contextos:
            continue

        palavras_usadas.add(palavra_principal)
        # evita repetir palavras relacionadas nas próximas rodadas (server-side)
        for contexto in contextos:
            for w in (contexto.get("related_words") or []):
                if w:
                    palavras_usadas.add(w.lower())

        rodadas_geradas.append({
            "palavra_principal": palavra_principal,
            "contextos": contextos,
            "rodada_numero": len(rodadas_geradas) + 1,
        })

    # Seleciona a 1ª rodada e já define o contexto completo atual
    rodada_atual_data = rodadas_geradas[0]
    contexto_escolhido = random.choice(rodada_atual_data["contextos"])

    estado_do_jogo = {
        "partida_em_andamento": True,
        "rodada_atual": 1,  # 1-based
        "rodadas": rodadas_geradas,
        "pontuacao_total": 0,
        "tempo_inicio_rodada": time.time(),
        "contexto_corrente": contexto_escolhido,  # guarda o COMPLETO
        "rodadas_acertadas": 0,
        "tentativas_usadas": 0,
        "max_tentativas": 5,
    }

    return {
        "status": "sucesso",
        "rodada": estado_do_jogo["rodada_atual"],
        "palavra_principal": rodada_atual_data["palavra_principal"],
        "contexto_da_rodada": contexto_publico(contexto_escolhido),
        "pontuacao_total": estado_do_jogo["pontuacao_total"],
        "rodadas_acertadas": estado_do_jogo["rodadas_acertadas"],
        "tentativas_restantes": estado_do_jogo["max_tentativas"],
    }


def _avancar_para_proxima_rodada(pontuacao_rodada: int, acertou: bool):
    """
    Avança para a próxima rodada (ou finaliza), zerando tentativas_usadas,
    atualizando tempo e contexto. Retorna o payload de resposta.
    """
    global estado_do_jogo

    rodadas = estado_do_jogo["rodadas"]
    total_rodadas = len(rodadas)

    # soma no total
    estado_do_jogo["pontuacao_total"] += pontuacao_rodada

    # próxima
    proximo_idx = estado_do_jogo["rodada_atual"]  # pois rodada_atual é 1-based
    if proximo_idx >= total_rodadas:
        # fim de jogo
        estado_do_jogo["partida_em_andamento"] = False
        return {
            "status": "fim",
            "pontuacao_final": estado_do_jogo["pontuacao_total"],
            "pontuacao_rodada": pontuacao_rodada,
            "acertou": acertou,
            "rodadas_acertadas": estado_do_jogo["rodadas_acertadas"],
        }

    # ainda há próxima
    estado_do_jogo["rodada_atual"] = proximo_idx + 1
    rodada_data_proxima = rodadas[proximo_idx]
    contexto_escolhido = random.choice(rodada_data_proxima["contextos"])

    estado_do_jogo["tempo_inicio_rodada"] = time.time()
    estado_do_jogo["contexto_corrente"] = contexto_escolhido
    estado_do_jogo["tentativas_usadas"] = 0  # reseta tentativas para a nova rodada

    return {
        "status": "proxima_rodada",
        "rodada": estado_do_jogo["rodada_atual"],
        "palavra_principal": rodada_data_proxima["palavra_principal"],
        "contexto_da_rodada": contexto_publico(contexto_escolhido),
        "pontuacao_total": estado_do_jogo["pontuacao_total"],
        "pontuacao_rodada": pontuacao_rodada,
        "acertou": acertou,
        "rodadas_acertadas": estado_do_jogo["rodadas_acertadas"],
        "tentativas_restantes": estado_do_jogo["max_tentativas"],
    }


@app.post("/submeter_resposta")
async def submeter_resposta(resposta: dict):
    """
    Responde a rodada:
      - Se resposta vazia => tratar como "pular" (avança com 0).
      - Se errar e ainda houver tentativas => status 'mesma_rodada' (não avança).
      - Se errar na 5ª => avança com 0.
      - Se acertar => pontua (base + bônus de tentativa) e avança.
    """
    global estado_do_jogo

    if not estado_do_jogo.get("partida_em_andamento"):
        raise HTTPException(status_code=409, detail="Partida não está em andamento.")

    idx_atual = estado_do_jogo["rodada_atual"] - 1  # 0-based
    rodadas = estado_do_jogo["rodadas"]
    total_rodadas = len(rodadas)

    if idx_atual < 0 or idx_atual >= total_rodadas:
        estado_do_jogo["partida_em_andamento"] = False
        return {
            "status": "fim",
            "pontuacao_final": estado_do_jogo.get("pontuacao_total", 0),
            "pontuacao_rodada": 0,
            "acertou": False,
            "rodadas_acertadas": estado_do_jogo.get("rodadas_acertadas", 0),
        }

    tempo_decorrido = max(0, int(time.time() - (estado_do_jogo["tempo_inicio_rodada"] or time.time())))
    resposta_original = (resposta.get("palavra_jogador") or "").strip()
    logging.info("Resposta (original): %s", resposta_original)

    # "Pular" (resposta vazia): avança com 0
    if _norm_basic(resposta_original) == "":
        return _avancar_para_proxima_rodada(pontuacao_rodada=0, acertou=False)

    # contexto e lista de antônimos (server-side)
    contexto_corrente = estado_do_jogo.get("contexto_corrente") or {}
    related = contexto_corrente.get("related_words") or []

    # tentativa atual (após submeter esta)
    tentativa_atual = estado_do_jogo["tentativas_usadas"] + 1
    max_tentativas = estado_do_jogo.get("max_tentativas", 5)

    # matching robusto: compara conjuntos de variantes
    resposta_variants = _norm_variants(resposta_original)
    posicao_sinonimo = -1
    for i, w in enumerate(related):
        if _norm_variants(w) & resposta_variants:
            posicao_sinonimo = i
            break

    acertou = (posicao_sinonimo >= 0)

    # Se acertou: soma acerto, calcula pontos (base + bônus de tentativa) e avança
    if acertou:
        estado_do_jogo["rodadas_acertadas"] += 1

        pontos_base = calcular_pontuacao_rodada(
            True,
            tempo_decorrido,
            posicao_sinonimo,
            contexto_corrente,
        )
        pontos_bonus = bonus_tentativa(tentativa_atual)
        pontuacao_rodada = pontos_base + pontos_bonus

        return _avancar_para_proxima_rodada(pontuacao_rodada=pontuacao_rodada, acertou=True)

    # Não acertou
    estado_do_jogo["tentativas_usadas"] = tentativa_atual

    if tentativa_atual < max_tentativas:
        # Permanece na mesma rodada, sem pontuação
        rodada_atual_data = rodadas[idx_atual]
        tent_rest = max_tentativas - tentativa_atual
        return {
            "status": "mesma_rodada",
            "rodada": estado_do_jogo["rodada_atual"],
            "palavra_principal": rodada_atual_data["palavra_principal"],
            "contexto_da_rodada": contexto_publico(contexto_corrente),
            "pontuacao_total": estado_do_jogo["pontuacao_total"],
            "pontuacao_rodada": 0,
            "acertou": False,
            "rodadas_acertadas": estado_do_jogo["rodadas_acertadas"],
            "tentativas_restantes": tent_rest,
        }

    # Errou na 5ª (ou mais): avança com 0
    estado_do_jogo["tentativas_usadas"] = 0
    return _avancar_para_proxima_rodada(pontuacao_rodada=0, acertou=False)




def _norm_basic(s: str) -> str:
    if s is None:
        return ""
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.lower().strip()
    # colapsa espaços múltiplos
    s = re.sub(r"\s{2,}", " ", s)
    return s

# compatibilidade com chamadas antigas
def _norm(s: str) -> str:
    return _norm_basic(s)

def _norm_variants(s: str) -> set[str]:
    """
    Gera formas equivalentes: sem acento, minúscula, hífen<->espaço,
    removendo hífen e/ou espaços, e normalizando tipos de traço.
    """
    b = _norm_basic(s)
    b = b.replace("–", "-").replace("—", "-").replace("_", "-")
    v = {b}
    v.add(b.replace("-", " "))
    v.add(b.replace("-", ""))   # sem hífen
    v.add(b.replace(" ", ""))   # sem espaços
    v.add(b.replace("-", " ").strip())
    return {re.sub(r"\s{2,}", " ", x).strip() for x in v}

@app.get("/contexto/{context_id}")
async def get_contexto_by_id(context_id: int):
    """
    Busca um contexto específico pelo seu ID único.
    Esta rota é mais segura para o histórico do que /related_words.
    """
    if db is None:
        raise HTTPException(status_code=500, detail="DB não inicializado.")

    contexto = await db.get_antonyms_context(context_id)
    if not contexto:
        raise HTTPException(status_code=404, detail="Contexto não encontrado.")

    # Retorna apenas as palavras, mas poderia retornar o objeto todo se quisesse
    words = [w for w in contexto.get("related_words", []) if w]
    return {"status": "sucesso", "related_words": words}
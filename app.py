import time
import random
import logging
from typing import Dict, Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from cache.client import AntonymsContextDb
from cache.configuration import create_antonyms_context_index
from cache.helpers import calcular_pontuacao_rodada
from main import obter_palavra_aleatoria_do_redis

# Configurações iniciais
logging.basicConfig(level=logging.INFO)
app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# Estado do jogo em memória (por sessão simples)
estado_do_jogo: Dict[str, Any] = {}

@app.on_event("startup")
async def startup_event():
    db = AntonymsContextDb()
    await create_antonyms_context_index(db, reset=False)
    app.state.db = db
    logging.info("Startup completo: Redis pronto e índice criado.")

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.post("/iniciar_partida")
async def iniciar_partida():
    db: AntonymsContextDb = app.state.db
    # Cria ID e chave para o set de palavras usadas
    partida_id = await db.redis.incr("partida:id_counter")
    chave_used_set = f"partida:{partida_id}:palavras_usadas"
    await db.redis.delete(chave_used_set)

    rodadas = []
    # Gera 12 rodadas
    for _ in range(12):
        entry = await obter_palavra_aleatoria_do_redis(db, chave_used_set)
        if not entry:
            return {"status": "erro", "erro": "Não foi possível gerar palavras suficientes."}
        rodadas.append({"palavra_principal": entry["main_word"], "contextos": entry["contexts"]})

    # Inicia estado
    estado_do_jogo["rodadas"] = rodadas
    estado_do_jogo["rodada_atual"] = 1
    estado_do_jogo["pontuacao_total"] = 0

    atual = rodadas[0]
    contexto = random.choice(atual["contextos"])
    estado_do_jogo["tempo_inicio_rodada"] = time.time()

    return {
        "status": "sucesso",
        "rodada": 1,
        "palavra_principal": atual["palavra_principal"],
        "contexto_da_rodada": contexto,
        "pontuacao_total": 0
    }

@app.post("/submeter_resposta")
async def submeter_resposta(request: Request):
    db: AntonymsContextDb = app.state.db
    data = await request.json()
    resposta = data.get("palavra_jogador", "").lower()
    tempo_seg = data.get("tempo_em_segundos", 0)
    contexto_enviado = data.get("contexto_enviado")

    idx = estado_do_jogo["rodada_atual"] - 1
    rodada_data = estado_do_jogo["rodadas"][idx]
    pont_rodada = calcular_pontuacao_rodada(
        rodada_data["palavra_principal"], resposta, tempo_seg, contexto_enviado
    )
    estado_do_jogo["pontuacao_total"] += pont_rodada

    # Checa fim de jogo
    if estado_do_jogo["rodada_atual"] >= len(estado_do_jogo["rodadas"]):
        total = estado_do_jogo["pontuacao_total"]
        estado_do_jogo.clear()
        return {"status": "fim", "pontuacao_final": total}

    # Próxima rodada
    estado_do_jogo["rodada_atual"] += 1
    prox = estado_do_jogo["rodadas"][idx + 1]
    contexto = random.choice(prox["contextos"])
    estado_do_jogo["tempo_inicio_rodada"] = time.time()

    return {
        "status": "proxima_rodada",
        "rodada": estado_do_jogo["rodada_atual"],
        "palavra_principal": prox["palavra_principal"],
        "contexto_da_rodada": contexto,
        "pontuacao_total": estado_do_jogo["pontuacao_total"],
        "pontuacao_rodada": pont_rodada
    }
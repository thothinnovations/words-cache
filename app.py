import asyncio
import logging
import random
import time
from typing import List, Optional
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from cache.client import AntonymsContextDb
from cache.configuration import create_antonyms_context_index
from cache.helpers import calcular_pontuacao_rodada
from scraper.functions import scrape_antonyms_find

from main import (
    start_db,
    carregar_dicionario,
    obter_palavra_com_contexto
)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

estado_do_jogo = {
    "partida_em_andamento": False,
    "rodada_atual": 0,
    "rodadas": [],
    "pontuacao_total": 0,
    "tempo_inicio_rodada": None,
}

db = None
dicionario = []


@app.on_event("startup")
async def startup_event():
    global db, dicionario
    db = AntonymsContextDb()
    try:
        await create_antonyms_context_index(db, reset=False)
        logging.info("Redis search index setup complete.")
    except Exception as e:
        logging.error(f"Failed to set up Redis search index: {e}")
    dicionario = carregar_dicionario('lexico.txt')
    if not dicionario:
        logging.error("Dicionário não foi carregado. Verifique o arquivo 'lexico.txt'.")


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/iniciar_partida")
async def iniciar_partida():
    global estado_do_jogo

    palavras_usadas = set()
    rodadas_geradas = []
    num_rodadas = 12

    while len(rodadas_geradas) < num_rodadas:
        palavra_principal = await obter_palavra_com_contexto(db, dicionario, palavras_usadas)

        if not palavra_principal:
            return {"erro": "Não foi possível gerar palavras suficientes para a partida."}

        contextos = await db.list_antonyms_contexts(main_word=palavra_principal)
        if not contextos:
            continue

        palavras_usadas.add(palavra_principal)
        for contexto in contextos:
            palavras_usadas.update(palavra.lower() for palavra in contexto['related_words'])

        rodadas_geradas.append({
            "palavra_principal": palavra_principal,
            "contextos": contextos,
            "rodada_numero": len(rodadas_geradas) + 1,
        })

    estado_do_jogo = {
        "partida_em_andamento": True,
        "rodada_atual": 1,
        "rodadas": rodadas_geradas,
        "pontuacao_total": 0,
        "tempo_inicio_rodada": time.time(),
    }

    rodada_atual_data = estado_do_jogo["rodadas"][0]
    contexto_escolhido = random.choice(rodada_atual_data["contextos"])

    return {
        "status": "sucesso",
        "rodada": estado_do_jogo["rodada_atual"],
        "palavra_principal": rodada_atual_data["palavra_principal"],
        "contexto_da_rodada": contexto_escolhido,
        "pontuacao_total": estado_do_jogo["pontuacao_total"]
    }


@app.post("/submeter_resposta")
async def submeter_resposta(resposta: dict):
    global estado_do_jogo

    if not estado_do_jogo["partida_em_andamento"]:
        return {"erro": "Partida não está em andamento."}

    rodada_atual_data = estado_do_jogo["rodadas"][estado_do_jogo["rodada_atual"] - 1]

    tempo_decorrido = int(time.time() - estado_do_jogo["tempo_inicio_rodada"])
    resposta_do_jogador = resposta.get("palavra_jogador", "").lower()

    contexto_enviado = resposta.get("contexto_enviado")

    posicao_sinonimo = -1
    resposta_correta = False

    if contexto_enviado:
        antonyms = contexto_enviado.get('related_words', [])
        try:
            posicao_sinonimo = antonyms.index(resposta_do_jogador)
            resposta_correta = True
        except ValueError:
            resposta_correta = False

    pontuacao_rodada = calcular_pontuacao_rodada(
        resposta_correta,
        tempo_decorrido,
        posicao_sinonimo
    )

    estado_do_jogo["pontuacao_total"] += pontuacao_rodada
    estado_do_jogo["rodada_atual"] += 1

    if estado_do_jogo["rodada_atual"] > 12:
        estado_do_jogo["partida_em_andamento"] = False
        return {
            "status": "fim",
            "pontuacao_final": estado_do_jogo["pontuacao_total"],
            "pontuacao_rodada": pontuacao_rodada
        }

    rodada_data_proxima = estado_do_jogo["rodadas"][estado_do_jogo["rodada_atual"] - 1]
    contexto_escolhido = random.choice(rodada_data_proxima["contextos"])
    estado_do_jogo["tempo_inicio_rodada"] = time.time()

    return {
        "status": "proxima_rodada",
        "rodada": estado_do_jogo["rodada_atual"],
        "palavra_principal": rodada_data_proxima["palavra_principal"],
        "contexto_da_rodada": contexto_escolhido,
        "pontuacao_total": estado_do_jogo["pontuacao_total"],
        "pontuacao_rodada": pontuacao_rodada
    }
import logging
import os
import random
import re
import time
from typing import Optional, List
from urllib.parse import urlencode

from authlib.integrations.starlette_client import OAuth
from starlette.responses import RedirectResponse
import unicodedata
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from starlette.config import Config
from starlette.middleware.sessions import SessionMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from cache.client import GameContextDb
from cache.configuration import create_game_context_index
from cache.helpers import calcular_pontos_palavra_pa, calcular_pontos_tempo
from main import listar_palavras_disponiveis

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


class ReportPayload(BaseModel):
    context_id: int


REVIEW_KEY_REDIS = "game:review_list"

GAME = os.getenv("GAME", "antonyms")
LB_KEY = f"leaderboard:{GAME}:global"



def _norm(s: str) -> str:
    s = s or ""
    s = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9\s]+", " ", s)   # remove pontuação
    s = re.sub(r"\s+", " ", s).strip()    # colapsa espaços
    return s

def bonus_tentativa(tentativas_usadas_nesta_rodada: int) -> int:
    bonuses = [500, 375, 250, 125, 0]
    idx = tentativas_usadas_nesta_rodada - 1
    return bonuses[idx] if 0 <= idx < len(bonuses) else 0


# =========================
# App
# =========================
app = FastAPI(title="Antonyms Game")
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")
config = Config(".env")
app.add_middleware(SessionMiddleware, secret_key=config("SECRET_KEY"))
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts="*")


estado_do_jogo = {
    "partida_em_andamento": False,
    "rodada_atual": 0,
    "rodadas": [],
    "pontuacao_total": 0,
    "tempo_inicio_rodada": None,
    "contexto_corrente": None,
    "rodadas_acertadas": 0,
    "tentativas_usadas": 0,
    "max_tentativas": 5,
}

db: Optional[GameContextDb] = None
dicionario: List[str] = []
reported_context_ids = set()
oauth = OAuth()
oauth.register(
    name="google",
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_id=config("GOOGLE_CLIENT_ID", default=None),
    client_secret=config("GOOGLE_CLIENT_SECRET", default=None),
    client_kwargs={"scope": "openid email profile"},
)

def contexto_publico(ctx: dict | None) -> dict:
    ctx = ctx or {}
    return {
        "antonyms_context_id": ctx.get("antonyms_context_id") or ctx.get("id"),
        "context_number": ctx.get("context_number"),
        "context_tip": ctx.get("context_tip") or "—",
    }


@app.on_event("startup")
async def startup_event():
    global db, dicionario, reported_context_ids
    db = GameContextDb(game_mode="antonyms")
    try:
        await create_game_context_index(db, reset=False)
    except Exception as e:
        logging.error(f"Failed to set up Redis index: {e}")

    try:
        reported_ids_from_redis = await db.redis.smembers(REVIEW_KEY_REDIS)
        reported_context_ids = {int(x) for x in reported_ids_from_redis}
    except Exception as e:
        logging.error(f"Erro ao carregar lista de revisão: {e}")

    dicionario_completo = await listar_palavras_disponiveis(db)
    palavras_reportadas = set()
    for context_id in reported_context_ids:
        ctx = await db.get_context(context_id)
        if ctx and ctx.get("main_word"):
            palavras_reportadas.add(ctx["main_word"])
    dicionario = [p for p in dicionario_completo if p not in palavras_reportadas]
    logging.info(f"{len(dicionario)} palavras disponíveis para o jogo (antonyms).")


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    user = request.session.get('user')
    return templates.TemplateResponse("index.html", {"request": request, "user": user})


@app.post("/iniciar_partida")
async def iniciar_partida():
    global estado_do_jogo, db, dicionario, reported_context_ids
    if db is None:
        raise HTTPException(status_code=500, detail="DB não inicializado.")

    palavras_usadas = set()
    rodadas_geradas = []
    num_rodadas = 12
    candidatas = random.sample(dicionario, len(dicionario)) if dicionario else []
    while len(rodadas_geradas) < num_rodadas and candidatas:
        palavra = candidatas.pop()
        if palavra in palavras_usadas:
            continue
        todos_contextos = await db.list_contexts(main_word=palavra)
        if not todos_contextos:
            continue
        contextos_validos = [
            ctx for ctx in todos_contextos
            if (ctx.get("antonyms_context_id") or ctx.get("id")) not in reported_context_ids
        ]
        if not contextos_validos:
            continue
        palavras_usadas.add(palavra)
        rodadas_geradas.append({
            "palavra_principal": palavra,
            "contextos": contextos_validos,
            "rodada_numero": len(rodadas_geradas) + 1
        })

    if len(rodadas_geradas) < num_rodadas:
        raise HTTPException(status_code=500, detail="Não foi possível gerar palavras suficientes para a partida.")

    rodada_atual_data = rodadas_geradas[0]
    contexto_escolhido = random.choice(rodada_atual_data["contextos"])
    estado_do_jogo = {
        "partida_em_andamento": True,
        "rodada_atual": 1,
        "rodadas": rodadas_geradas,
        "pontuacao_total": 0,
        "tempo_inicio_rodada": time.time(),
        "contexto_corrente": contexto_escolhido,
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


async def _salvar_pontuacao_no_leaderboard(request: Request, pontuacao_final: int):
    if not db:
        return
    user = request.session.get('user')
    if not user:
        return
    user_id = f"google:{user['sub']}"
    leaderboard_key = "leaderboard:global"
    old = await db.redis.zscore(leaderboard_key, user_id)
    if old is None or pontuacao_final > old:
        await db.redis.zadd(leaderboard_key, {user_id: pontuacao_final})


@app.get("/api/leaderboard")
async def get_leaderboard():
    if not db:
        raise HTTPException(status_code=500, detail="DB não inicializado.")
    leaderboard_key = "leaderboard:global"
    top_users_raw = await db.redis.zrevrange(leaderboard_key, 0, 9, withscores=True)
    leaderboard = []
    rank = 1
    for user_id_str, score in top_users_raw:
        profile = await db.redis.hgetall(f"user:{user_id_str}")
        if profile:
            leaderboard.append({
                "rank": rank, "name": profile.get("name", "Jogador Anônimo"),
                "picture": profile.get("picture", ""), "score": int(score)
            })
            rank += 1
    return {"leaderboard": leaderboard}


@app.get("/contexto/{context_id}")
async def get_contexto(context_id: int):
    if not db:
        raise HTTPException(status_code=500, detail="DB não inicializado.")
    ctx = await db.get_context(context_id)
    if not ctx:
        raise HTTPException(status_code=404, detail="Contexto não encontrado.")
    return ctx


@app.post("/api/reportar-palavra")
async def reportar(payload: ReportPayload):
    if not db:
        raise HTTPException(status_code=500, detail="DB não inicializado.")
    cid = payload.context_id
    if not isinstance(cid, int) or cid <= 0:
        raise HTTPException(status_code=400, detail="ID de contexto inválido.")
    await db.redis.sadd(REVIEW_KEY_REDIS, str(cid))
    reported_context_ids.add(cid)
    return {"status": "sucesso", "message": f"Contexto {cid} reportado."}


@app.post("/submeter_resposta")
async def submeter_resposta(request: Request, resposta: dict):
    global estado_do_jogo
    if not estado_do_jogo.get("partida_em_andamento"):
        raise HTTPException(status_code=409, detail="Nenhuma partida em andamento.")

    palavra = (resposta or {}).get("palavra_jogador", "") or ""
    tempo = int((resposta or {}).get("tempo_em_segundos", 0) or 0)
    estado_do_jogo["tentativas_usadas"] += 1
    tentativas_usadas = estado_do_jogo["tentativas_usadas"]
    restantes = estado_do_jogo["max_tentativas"] - tentativas_usadas

    ctx = estado_do_jogo["contexto_corrente"] or {}
    answers = [a for a in (ctx.get("related_words") or []) if isinstance(a, str)]
    norm_answers = [_norm(a) for a in answers]
    norm_player = _norm(palavra)

    acertou = norm_player in norm_answers and norm_player != ""
    pontos_palavra = pontos_tempo = pontos_bonus = 0

    if acertou:
        pos = norm_answers.index(norm_player)
        pontos_palavra = calcular_pontos_palavra_pa(pos, len(norm_answers))
        pontos_tempo = calcular_pontos_tempo(tempo)
        pontos_bonus = bonus_tentativa(tentativas_usadas)
        pontuacao_rodada = pontos_palavra + pontos_tempo + pontos_bonus
        estado_do_jogo["rodadas_acertadas"] += 1

        resp = await _avancar_para_proxima_rodada(
            request, pontuacao_rodada, True,
            pontos_palavra, pontos_tempo, pontos_bonus, resposta_correta=answers[pos]
        )
        resp["mostrar_intermediaria"] = True
        resp["status_frontend"] = "fim_rodada"
        return resp

    # Se ainda tem tentativa, permanece na mesma rodada
    if restantes > 0:
        return {"status": "mesma_rodada", "tentativas_restantes": restantes}


    pontuacao_rodada = 0
    resposta_correta = answers[0] if answers else ""
    resp = await _avancar_para_proxima_rodada(
        request, pontuacao_rodada, False, 0, 0, 0, resposta_correta=resposta_correta
    )
    resp["mostrar_intermediaria"] = True
    resp["status_frontend"] = "fim_rodada"
    return resp


async def _avancar_para_proxima_rodada(
        request: Request, pontuacao_rodada: int, acertou: bool,
        pontos_palavra: int, pontos_tempo: int, pontos_bonus: int, resposta_correta: str
):
    global estado_do_jogo
    estado_do_jogo["pontuacao_total"] += pontuacao_rodada

    proximo_idx = estado_do_jogo["rodada_atual"]
    payload = {
        "pontuacao_rodada": pontuacao_rodada,
        "acertou": acertou,
        "rodadas_acertadas": estado_do_jogo["rodadas_acertadas"],
        "pontuacao_total": estado_do_jogo["pontuacao_total"],
        "pontuacao_detalhada": {
            "palavra": pontos_palavra, "tempo": pontos_tempo, "bonus": pontos_bonus
        },
        "resposta_correta": resposta_correta,
    }

    if proximo_idx >= len(estado_do_jogo["rodadas"]):
        estado_do_jogo["partida_em_andamento"] = False
        await _salvar_pontuacao_no_leaderboard(request, estado_do_jogo["pontuacao_total"])
        payload.update({"status": "fim", "pontuacao_final": estado_do_jogo["pontuacao_total"]})
        return payload

    rodada_data_proxima = estado_do_jogo["rodadas"][proximo_idx]
    contexto_escolhido = random.choice(rodada_data_proxima["contextos"])

    payload.update({
        "status": "proxima_rodada",
        "rodada": proximo_idx + 1,
        "palavra_principal": rodada_data_proxima["palavra_principal"],
        "contexto_da_rodada": contexto_publico(contexto_escolhido),
        "tentativas_restantes": estado_do_jogo["max_tentativas"],
    })

    estado_do_jogo["rodada_atual"] += 1
    estado_do_jogo["tempo_inicio_rodada"] = time.time()
    estado_do_jogo["contexto_corrente"] = contexto_escolhido
    estado_do_jogo["tentativas_usadas"] = 0
    return payload

@app.post("/pular")
async def pular(request: Request):
    if not estado_do_jogo.get("partida_em_andamento"):
        raise HTTPException(status_code=409, detail="Nenhuma partida em andamento.")

    ctx = estado_do_jogo.get("contexto_corrente") or {}
    answers = [a for a in (ctx.get("related_words") or []) if isinstance(a, str)]
    resposta = answers[0] if answers else ""

    payload = await _avancar_para_proxima_rodada(
        request,
        pontuacao_rodada=0,
        acertou=False,
        pontos_palavra=0,
        pontos_tempo=0,
        pontos_bonus=0,
        resposta_correta=resposta
    )
    # dica de compatibilidade com o front:
    payload["mostrar_intermediaria"] = True
    payload["status_frontend"] = "fim_rodada"
    return payload



@app.get("/login/google")
async def login_google(request: Request):
    # redirect_uri LIMPO, sem query string
    redirect_uri = str(request.url_for("auth_google")).replace("http://", "https://")
    logging.info(f"[OAuth] redirect_uri = {redirect_uri}")  # confira no log e cadastre igual no Console
    return await oauth.google.authorize_redirect(request, redirect_uri)

@app.get("/auth/google")
async def auth_google(request: Request):
    global db
    # troca code por token
    token = await oauth.google.authorize_access_token(request)

    # pega userinfo (bem direto)
    userinfo = token.get("userinfo") or {}
    if not userinfo:
        userinfo = await oauth.google.userinfo(token=token)

    if not userinfo:
        raise HTTPException(status_code=400, detail="Não foi possível obter userinfo do Google.")

    # salva na sessão (pra leaderboard, etc.)
    request.session["user"] = {
        "sub": userinfo.get("sub"),
        "name": userinfo.get("name"),
        "email": userinfo.get("email"),
        "picture": userinfo.get("picture"),
    }

    try:
        if db and userinfo.get("sub"):
            user_id = f"google:{userinfo['sub']}"
            await db.redis.hset(f"user:{user_id}", mapping={
                "name": userinfo.get("name") or "",
                "picture": userinfo.get("picture") or "",
            })
    except Exception:
        pass

    # fecha popup e recarrega aba mãe (ou volta pra / como fallback)
    return HTMLResponse("""
        <!doctype html><html><body>
        <script>
          try {
            if (window.opener && !window.opener.closed) {
              window.opener.location.reload();
              window.close();
            } else {
              window.location.replace("/");
            }
          } catch (e) {
            window.location.replace("/");
          }
        </script>
        Fechando…
        </body></html>
    """)

@app.post("/logout")
async def logout(request: Request):
    request.session.pop("user", None)
    return {"status": "ok"}

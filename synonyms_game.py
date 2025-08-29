import logging
import os
import random
import re
import time
from typing import Optional, List

import unicodedata
from authlib.integrations.starlette_client import OAuth
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from starlette.config import Config
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import RedirectResponse
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from cache.client import GameContextDb
from cache.configuration import create_game_context_index
from cache.helpers import calcular_pontos_palavra_pa, calcular_pontos_tempo
from main import listar_palavras_disponiveis

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

# =============================
# Constantes
# =============================
GAME = os.getenv("GAME", "antonyms")
LB_KEY = f"leaderboard:{GAME}:global"
REVIEW_KEY_REDIS = "game:Sreview_list"

# =============================
# Helpers
# =============================
def _norm(s: str) -> str:
    s = s or ""
    s = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s

def bonus_tentativa(tentativas_usadas: int) -> int:
    bonuses = [500, 375, 250, 125, 0]
    idx = tentativas_usadas - 1
    return bonuses[idx] if 0 <= idx < len(bonuses) else 0

def _ctx_id(ctx: dict) -> Optional[int]:
    v = ctx.get("synonyms_context_id") or ctx.get("id")
    try:
        return int(v) if v is not None else None
    except Exception:
        return None

def _ctx_valido(ctx: dict, reported_context_ids: set) -> bool:
    if not isinstance(ctx, dict):
        return False
    cid = _ctx_id(ctx)
    if not cid or cid in reported_context_ids:
        return False
    mw = ctx.get("main_word")
    if not isinstance(mw, str) or not mw.strip():
        return False
    rel = ctx.get("related_words") or []
    if not isinstance(rel, list) or not any(isinstance(x, str) and x.strip() for x in rel):
        return False
    return True

def contexto_publico(ctx: dict | None) -> dict:
    ctx = ctx or {}
    return {
        "synonyms_context_id": ctx.get("synonyms_context_id") or ctx.get("id"),
        "context_number": ctx.get("context_number"),
        "context_tip": ctx.get("context_tip") or "—",
    }

# =============================
# App
# =============================
app = FastAPI(title="Synonyms Game")
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")
config = Config(".env")

app.add_middleware(SessionMiddleware, secret_key=config("SECRET_KEY", default="changeme"), same_site="lax")
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts="*")

oauth = OAuth()
oauth.register(
    name="google",
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_id=config("GOOGLE_CLIENT_ID", default=None),
    client_secret=config("GOOGLE_CLIENT_SECRET", default=None),
    client_kwargs={"scope": "openid email profile"},
)

db: Optional[GameContextDb] = None
dicionario: List[str] = []
reported_context_ids = set()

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

class ReportPayload(BaseModel):
    context_id: int

# =============================
# Startup
# =============================
@app.on_event("startup")
async def startup_event():
    global db, dicionario, reported_context_ids
    db = GameContextDb(game_mode=GAME)
    try:
        await create_game_context_index(db, reset=False)
    except Exception as e:
        logging.error(f"Erro criando índice Redis: {e}")

    try:
        reported_context_ids = {int(x) for x in await db.redis.smembers(REVIEW_KEY_REDIS)}
    except Exception as e:
        logging.error(f"Erro ao carregar reported ids: {e}")

    # Mantém a MESMA referência de lista ([:]!) para quem usa dicionário externamente
    todas = await listar_palavras_disponiveis(db)
    banidas = set()
    for cid in reported_context_ids:
        ctx = await db.get_context(cid)
        if ctx and ctx.get("main_word"):
            banidas.add(ctx["main_word"])
    dicionario[:] = [p for p in todas if p not in banidas]
    logging.info(f"{len(dicionario)} palavras carregadas para {GAME}.")

# =============================
# Rotas do jogo
# =============================
@app.post("/syn/iniciar_partida")
async def iniciar_partida():
    """
    SEM ERRO de 'contextos insuficientes':
    - Ignora filtro por palavra (que causava 500) e monta as 12 rodadas direto de um pool global.
    - Garante contextos válidos e remove reportados.
    - Tenta priorizar palavras distintas; se faltar, repete palavra.
    """
    global estado_do_jogo
    if not db:
        raise HTTPException(status_code=500, detail="DB não inicializado.")

    NUM = 12

    # Pool grande de contextos do Redis
    pool = await db.list_contexts(limit=8000)
    pool = [c for c in pool if _ctx_valido(c, reported_context_ids)]
    if not pool:
        raise HTTPException(status_code=500, detail="Base de contextos vazia (contate o admin).")

    # Agrupa por main_word para priorizar unicidade
    by_word: dict[str, list] = {}
    for c in pool:
        w = (c.get("main_word") or "").strip()
        if not w:
            continue
        by_word.setdefault(w, []).append(c)

    palavras = list(by_word.keys())
    random.shuffle(palavras)

    rodadas: List[dict] = []
    # 1) palavras únicas
    for w in palavras:
        if len(rodadas) >= NUM:
            break
        ctxs = by_word[w]
        if not ctxs:
            continue
        rodadas.append({
            "palavra_principal": w,
            "contextos": ctxs,
            "rodada_numero": len(rodadas) + 1
        })

    # 2) se ainda faltar, permite repetir palavra
    if len(rodadas) < NUM:
        random.shuffle(pool)
        while len(rodadas) < NUM and pool:
            c = pool.pop()
            w = (c.get("main_word") or "—").strip() or "—"
            rodadas.append({
                "palavra_principal": w,
                "contextos": [c],
                "rodada_numero": len(rodadas) + 1
            })

    # Monta estado
    ctx0 = random.choice(rodadas[0]["contextos"])
    estado_do_jogo.update({
        "partida_em_andamento": True,
        "rodada_atual": 1,
        "rodadas": rodadas,
        "pontuacao_total": 0,
        "tempo_inicio_rodada": time.time(),
        "contexto_corrente": ctx0,
        "rodadas_acertadas": 0,
        "tentativas_usadas": 0,
        "max_tentativas": 5,
    })
    return {
        "status": "sucesso",
        "rodada": 1,
        "palavra_principal": rodadas[0]["palavra_principal"],
        "contexto_da_rodada": contexto_publico(ctx0),
        "pontuacao_total": 0,
        "rodadas_acertadas": 0,
        "tentativas_restantes": 5,
    }

@app.post("/syn/submeter_resposta")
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
            pontos_palavra, pontos_tempo, pontos_bonus,
            resposta_correta=answers[pos] if answers else ""
        )
        resp["mostrar_intermediaria"] = True
        resp["status_frontend"] = "fim_rodada"
        return resp

    if restantes > 0:
        return {"status": "mesma_rodada", "tentativas_restantes": restantes}

    # errou e acabou as tentativas
    pontuacao_rodada = 0
    resposta_correta = answers[0] if answers else ""
    resp = await _avancar_para_proxima_rodada(
        request, pontuacao_rodada, False, 0, 0, 0, resposta_correta=resposta_correta
    )
    if resp.get("status") != "fim":
        resp["mostrar_intermediaria"] = True
        resp["status_frontend"] = "fim_rodada"
    return resp

@app.post("/syn/pular")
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
    payload["mostrar_intermediaria"] = True
    payload["status_frontend"] = "fim_rodada"
    return payload

async def _avancar_para_proxima_rodada(
    request: Request,
    pontuacao_rodada: int,
    acertou: bool,
    pontos_palavra: int,
    pontos_tempo: int,
    pontos_bonus: int,
    resposta_correta: str,
):
    global estado_do_jogo
    estado_do_jogo["pontuacao_total"] += pontuacao_rodada

    proximo_idx = estado_do_jogo["rodada_atual"]
    payload = {
        "pontuacao_rodada": pontuacao_rodada,
        "acertou": acertou,
        "rodadas_acertadas": estado_do_jogo["rodadas_acertadas"],
        "pontuacao_total": estado_do_jogo["pontuacao_total"],
        "pontuacao_detalhada": {"palavra": pontos_palavra, "tempo": pontos_tempo, "bonus": pontos_bonus},
        "resposta_correta": resposta_correta,
    }

    # fim do jogo
    if proximo_idx >= len(estado_do_jogo["rodadas"]):
        estado_do_jogo["partida_em_andamento"] = False
        await _salvar_pontuacao_no_leaderboard(request, estado_do_jogo["pontuacao_total"])
        payload.update({"status": "fim", "pontuacao_final": estado_do_jogo["pontuacao_total"]})
        return payload

    # próxima rodada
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

# =============================
# Leaderboard
# =============================
async def _salvar_pontuacao_no_leaderboard(request: Request, pontuacao_final: int):
    if not db:
        return
    user = request.session.get("user")
    if not user:
        return
    user_id = f"google:{user['sub']}"
    old = await db.redis.zscore(LB_KEY, user_id)
    if old is None or pontuacao_final > old:
        await db.redis.zadd(LB_KEY, {user_id: pontuacao_final})
        await db.redis.hset(f"user:{user_id}", mapping={
            "name": user.get("name") or "",
            "picture": user.get("picture") or "",
        })

@app.get("/api/leaderboard")
async def get_leaderboard():
    if not db:
        raise HTTPException(status_code=500, detail="DB não inicializado.")

    def b2s(x):
        return x.decode() if isinstance(x, (bytes, bytearray)) else x

    raw = await db.redis.zrevrange(LB_KEY, 0, 9, withscores=True)
    out = []
    rank = 1
    for raw_member, raw_score in raw:
        user_id = b2s(raw_member)
        score = int(raw_score)
        prof_raw = await db.redis.hgetall(f"user:{user_id}")
        profile = {b2s(k): b2s(v) for k, v in (prof_raw or {}).items()}
        name = profile.get("name") or "Jogador Anônimo"
        picture = profile.get("picture") or ""
        out.append({"rank": rank, "name": name, "picture": picture, "score": score})
        rank += 1
    return {"leaderboard": out}

# =============================
# Dados de contexto
# =============================
@app.get("/syn/contexto/{cid}")
async def get_contexto(cid: int):
    if not db:
        raise HTTPException(status_code=500, detail="DB não inicializado.")
    ctx = await db.get_context(cid)
    if not ctx:
        raise HTTPException(status_code=404, detail="Contexto não encontrado.")
    return {"related_words": [w for w in (ctx.get("related_words") or []) if w]}

@app.post("/api/reportar-palavra")
async def reportar(payload: ReportPayload):
    if not db:
        raise HTTPException(status_code=500, detail="DB não inicializado.")
    await db.redis.sadd(REVIEW_KEY_REDIS, str(payload.context_id))
    reported_context_ids.add(payload.context_id)
    return {"status": "ok"}

# =============================
# Autenticação
# =============================
@app.get("/login/google")
async def login_google(request: Request):
    next_url = request.query_params.get("next") or "/"
    request.session["oauth_next"] = next_url

    redirect_uri = str(request.url_for("auth_google"))
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    if proto == "https":
        redirect_uri = redirect_uri.replace("http://", "https://")

    return await oauth.google.authorize_redirect(request, redirect_uri)

@app.get("/auth/google")
async def auth_google(request: Request):
    token = await oauth.google.authorize_access_token(request)
    userinfo = token.get("userinfo") or {}
    if not userinfo:
        raise HTTPException(status_code=400, detail="Login Google falhou.")

    request.session["user"] = {
        "sub": userinfo.get("sub"),
        "name": userinfo.get("name"),
        "email": userinfo.get("email"),
        "picture": userinfo.get("picture"),
    }

    try:
        if db and userinfo.get("sub"):
            uid = f"google:{userinfo['sub']}"
            await db.redis.hset(f"user:{uid}", mapping={
                "name": userinfo.get("name") or "",
                "picture": userinfo.get("picture") or "",
            })
    except Exception:
        pass

    next_url = request.session.pop("oauth_next", "/syn")
    return HTMLResponse(f"""
      <!doctype html><html><body><script>
        try {{
          if (window.opener && !window.opener.closed) {{
            window.opener.location.replace("{next_url}");
            window.close();
          }} else {{
            window.location.replace("{next_url}");
          }}
        }} catch (e) {{
          window.location.replace("{next_url}");
        }}
      </script></body></html>
    """)

@app.post("/logout")
async def logout(request: Request):
    request.session.pop("user", None)
    return {"status": "ok"}

# =============================
# Páginas
# =============================
@app.get("/syn", response_class=HTMLResponse)
async def synonyms_page(request: Request):
    user = request.session.get("user")
    return templates.TemplateResponse("synonyms.html", {"request": request, "user": user})

@app.get("/", include_in_schema=False)
async def root_redirect():
    return RedirectResponse(url="/syn", status_code=302)

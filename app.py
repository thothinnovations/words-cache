import logging
import random
import re
import time
from typing import Optional

from pydantic import BaseModel
from starlette.config import Config
from starlette.requests import Request as StarletteRequest
from starlette.middleware.sessions import SessionMiddleware
from authlib.integrations.starlette_client import OAuth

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
config = Config(".env")

# Adicionar middleware de sessão para guardar o estado do login
# A SECRET_KEY é essencial para a segurança dos cookies de sessão
app.add_middleware(SessionMiddleware, secret_key=config("SECRET_KEY"))

oauth = OAuth(config)

# Registrar o cliente OAuth do Google
oauth.register(
    name='google',
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={
        'scope': 'openid email profile'
    }
)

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
reported_context_ids = set()


class ReportPayload(BaseModel):
    context_id: int

REVIEW_KEY_REDIS = "game:review_list"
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
# app.py

# ... (no topo, junto com as outras variáveis globais)
palavras_reportadas = set()  # Novo: guarda as palavras cujos contextos foram reportados


# ...

# =========================
# Startup
# =========================

@app.on_event("startup")
async def startup_event():
    global db, dicionario, reported_context_ids
    db = AntonymsContextDb()
    try:
        await create_antonyms_context_index(db, reset=False)
        logging.info("Redis search index setup complete.")
    except Exception as e:
        logging.error(f"Failed to set up Redis search index: {e}")

    # Carregar IDs reportados diretamente do Redis
    try:
        # SMEMBERS retorna todos os IDs do nosso SET de revisão
        reported_ids_from_redis = await db.redis.smembers(REVIEW_KEY_REDIS)
        reported_context_ids = {int(id_str) for id_str in reported_ids_from_redis}
        logging.info(f"{len(reported_context_ids)} IDs de contexto carregados da lista de revisão do Redis.")
    except Exception as e:
        logging.error(f"Erro ao carregar a lista de revisão do Redis: {e}")

    # A lógica para filtrar o dicionário continua a mesma
    dicionario_completo = await listar_palavras_disponiveis(db)
    palavras_reportadas = set()
    for context_id in reported_context_ids:
        ctx = await db.get_antonyms_context(context_id)
        if ctx and ctx.get("main_word"):
            palavras_reportadas.add(ctx["main_word"])

    dicionario = [p for p in dicionario_completo if p not in palavras_reportadas]

    if not dicionario_completo:
        logging.error("Nenhuma palavra encontrada no Redis.")
    else:
        logging.info(f"{len(dicionario)} palavras disponíveis para o jogo após filtro.")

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
    global estado_do_jogo, db, dicionario, reported_context_ids

    if db is None:
        raise HTTPException(status_code=500, detail="DB não inicializado.")

    palavras_usadas = set()
    rodadas_geradas = []
    num_rodadas = 12

    # Usamos uma cópia embaralhada do dicionário para tentar palavras diferentes
    candidatas = random.sample(dicionario, len(dicionario))

    while len(rodadas_geradas) < num_rodadas and candidatas:
        palavra_principal = candidatas.pop()
        if palavra_principal in palavras_usadas:
            continue

        todos_contextos = await db.list_antonyms_contexts(main_word=palavra_principal)
        if not todos_contextos:
            continue

        # LÓGICA DE FILTRO: Remove os contextos cujos IDs foram reportados
        contextos_validos = [
            ctx for ctx in todos_contextos
            if (ctx.get("antonyms_context_id") or ctx.get("id")) not in reported_context_ids
        ]

        # Só usa a palavra se sobrou pelo menos um contexto válido
        if not contextos_validos:
            continue

        palavras_usadas.add(palavra_principal)
        rodadas_geradas.append({
            "palavra_principal": palavra_principal,
            "contextos": contextos_validos,  # Usa apenas os contextos válidos
            "rodada_numero": len(rodadas_geradas) + 1,
        })

    if len(rodadas_geradas) < num_rodadas:
        raise HTTPException(status_code=500, detail="Não foi possível gerar palavras suficientes para a partida.")

    # ... (o resto da função para iniciar o estado do jogo continua igual)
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


async def _avancar_para_proxima_rodada(request: Request, pontuacao_rodada: int, acertou: bool):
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
        # Fim de jogo: Salva a pontuação antes de retornar
        estado_do_jogo["partida_em_andamento"] = False
        pontuacao_final = estado_do_jogo["pontuacao_total"]

        # LINHA CRÍTICA ADICIONADA: Salva a pontuação no leaderboard
        await _salvar_pontuacao_no_leaderboard(request, pontuacao_final)

        return {
            "status": "fim",
            "pontuacao_final": pontuacao_final,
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


async def _salvar_pontuacao_no_leaderboard(request: Request, pontuacao_final: int):
    user = request.session.get('user')
    if not user or not db:
        return

    user_id = f"google:{user['sub']}"
    leaderboard_key = "leaderboard:global"

    # Pega a pontuação antiga do usuário
    pontuacao_antiga = await db.redis.zscore(leaderboard_key, user_id)

    # Só atualiza o placar se a nova pontuação for maior
    if pontuacao_antiga is None or pontuacao_final > pontuacao_antiga:
        await db.redis.zadd(leaderboard_key, {user_id: pontuacao_final})
        logging.info(f"Nova pontuação alta de {pontuacao_final} salva para o usuário {user_id}")
    else:
        logging.info(
            f"Pontuação {pontuacao_final} não é maior que a pontuação existente ({pontuacao_antiga}) para {user_id}. Não foi salva.")


@app.get("/api/leaderboard")
async def get_leaderboard():
    global db
    if not db:
        raise HTTPException(status_code=500, detail="DB não inicializado.")

    leaderboard_key = "leaderboard:global"
    # A biblioteca já retorna strings, não bytes
    top_users_raw = await db.redis.zrevrange(leaderboard_key, 0, 9, withscores=True)

    leaderboard = []
    rank = 1
    for user_id_str, score in top_users_raw: # A variável já é uma string
        try:

            user_profile = await db.redis.hgetall(f"user:{user_id_str}")

            if user_profile:
                leaderboard.append({
                    "rank": rank,
                    "name": user_profile.get('name', 'Jogador Anônimo'),
                    "picture": user_profile.get('picture', ''),
                    "score": int(score)
                })
                rank += 1
        except Exception as e:
            logging.warning(f"Item inválido encontrado no leaderboard e ignorado: {user_id_str} - Erro: {e}")
            continue

    return {"leaderboard": leaderboard}

@app.post("/submeter_resposta")
async def submeter_resposta(request: Request, resposta: dict):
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
        pontuacao_final = estado_do_jogo.get("pontuacao_total", 0)
        await _salvar_pontuacao_no_leaderboard(request, pontuacao_final)
        return {
            "status": "fim",
            "pontuacao_final": pontuacao_final,
            "pontuacao_rodada": 0,
            "acertou": False,
            "rodadas_acertadas": estado_do_jogo.get("rodadas_acertadas", 0),
        }

    tempo_decorrido = max(0, int(time.time() - (estado_do_jogo["tempo_inicio_rodada"] or time.time())))
    resposta_original = (resposta.get("palavra_jogador") or "").strip()
    logging.info("Resposta (original): %s", resposta_original)

    # "Pular" (resposta vazia): avança com 0
    if _norm_basic(resposta_original) == "":
        return await _avancar_para_proxima_rodada(request, pontuacao_rodada=0, acertou=False)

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

        return await _avancar_para_proxima_rodada(request, pontuacao_rodada=pontuacao_rodada, acertou=True)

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
    return await _avancar_para_proxima_rodada(request, pontuacao_rodada=0, acertou=False)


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
    v.add(b.replace("-", ""))  # sem hífen
    v.add(b.replace(" ", ""))  # sem espaços
    v.add(b.replace("-", " ").strip())
    return {re.sub(r"\s{2,}", " ", x).strip() for x in v}


# =========================
# Rotas de Autenticação
# =========================
@app.get('/auth/google', name='auth_google')
async def auth_google(request: Request):
    """
    Callback do Google após o login. Processa o token e cria a sessão.
    """
    global db
    try:
        # 1. Obtém o token de acesso
        token = await oauth.google.authorize_access_token(request)

        # 2. USA O TOKEN PARA BUSCAR AS INFORMAÇÕES DO USUÁRIO
        # Esta é a principal mudança. Em vez de "parse_id_token", usamos "userinfo".
        user_info = await oauth.google.userinfo(token=token)

        # 3. Salva o usuário na sessão do navegador
        request.session['user'] = dict(user_info)

        # 4. Salva o perfil do usuário no Redis para o leaderboard
        user_id = f"google:{user_info['sub']}"
        await db.redis.hset(f"user:{user_id}", mapping={
            "name": user_info.get('name', 'Jogador'),
            "picture": user_info.get('picture', ''),
            "email": user_info.get('email', '')
        })

        # 5. Fecha a janela de popup e recarrega a página principal
        return HTMLResponse('''
            <script>
                window.opener.location.reload();
                window.close();
            </script>
        ''')
    except Exception as e:
        # Loga o erro exato no console para facilitar a depuração
        logging.error(f"Erro durante o callback do OAuth: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Ocorreu um erro ao processar o login.")


@app.get('/login/google', name='login_google')
async def login_google(request: Request):
    """
    Redireciona o usuário para a página de login do Google.
    """
    # Gera a URL para a rota de callback chamada 'auth_google'
    redirect_uri = request.url_for('auth_google')

    # FORÇA o uso de HTTPS para corresponder à URL do ngrok e à configuração do Google
    redirect_uri = str(redirect_uri).replace("http://", "https://")

    # Redireciona o usuário para o Google com a URI correta e segura
    return await oauth.google.authorize_redirect(request, redirect_uri)


@app.get("/api/me")
async def get_current_user(request: StarletteRequest):
    user = request.session.get('user')
    if not user:
        return {"logged_in": False}
    return {"logged_in": True, "user": user}


@app.post("/logout")
async def logout(request: StarletteRequest):
    request.session.pop('user', None)
    return {"status": "success", "message": "Logged out"}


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


@app.post("/api/reportar-palavra")
async def reportar_palavra(payload: ReportPayload):
    context_id = payload.context_id
    if not isinstance(context_id, int) or context_id <= 0:
        raise HTTPException(status_code=400, detail="ID de contexto inválido.")

    try:

        await db.redis.sadd(REVIEW_KEY_REDIS, str(context_id))

        reported_context_ids.add(context_id)

        logging.info(f"Contexto ID {context_id} adicionado à lista de revisão no Redis.")
        return {"status": "sucesso", "message": f"Contexto {context_id} reportado."}
    except Exception as e:
        logging.error(f"Falha ao salvar o reporte para o ID {context_id} no Redis: {e}")
        raise HTTPException(status_code=500, detail="Não foi possível processar o reporte.")
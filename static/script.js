/* =========================================================
 * Jogo de Antônimos — Frontend (script.js)  (versão limpa)
 * - Estado de página: body.has-started / .is-playing / .show-restart / .kb-open
 * - Botão "Jogar de novo": só aparece no FIM (CSS usa .show-restart)
 * - iOS: calcula --vh/--kb e garante input visível sem "pulos"
 * =======================================================*/
console.log('⚙️ script.js carregado');

/* ===== Config tempo (por rodada) ===== */
const TIME_MAX_POINTS = 500;
const TIME_TOLERANCE = 3;

/* ===== Toast (Bootstrap) ===== */
function showToast({title = '', text = '', variant = 'primary', delay = 3500} = {}) {
    const isMobile = matchMedia('(max-width: 576px)').matches;

    const container = document.getElementById('toastContainer') || (() => {
        const el = document.createElement('div');
        el.id = 'toastContainer';
        document.body.appendChild(el);
        return el;
    })();

    if (isMobile) {
        Object.assign(container.style, {
            position: 'fixed',
            left: '50%',
            transform: 'translateX(-50%)',
            bottom: 'calc(env(safe-area-inset-bottom, 0px) + 12px)',
            width: 'min(480px, calc(100% - 24px))',
            display: 'grid',
            gridTemplateAreas: '"stack"',
            zIndex: 2000,
            padding: 0,
            pointerEvents: 'none',
        });
        container.className = '';
    } else {
        container.className = 'toast-container position-fixed top-0 end-0 p-3';
        container.style.zIndex = 2000;
        container.style.pointerEvents = 'none';
        container.style.display = '';
        container.style.width = '';
        container.style.left = '';
        container.style.transform = '';
        container.style.bottom = '';
    }

    const node = document.createElement('div');
    node.className = `toast align-items-center text-bg-${variant} border-0 shadow`;
    node.style.pointerEvents = 'auto';
    node.setAttribute('role', 'status');
    node.setAttribute('aria-live', 'polite');
    node.setAttribute('aria-atomic', 'true');
    if (isMobile) node.style.gridArea = 'stack';
    node.innerHTML = `
    <div class="d-flex">
      <div class="toast-body text-start">
        ${title ? `<div class="fw-bold mb-1">${title}</div>` : ''}${text || ''}
      </div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto"
              data-bs-dismiss="toast" aria-label="Fechar"></button>
    </div>
  `;
    container.insertBefore(node, container.firstChild);

    if (isMobile) {
        const count = container.querySelectorAll('.toast').length - 1;
        node.style.margin = '0';
        node.style.transform = `translateY(-${count * 8}px)`;
    }

    const toast = new bootstrap.Toast(node, {autohide: true, delay});
    node.addEventListener('hidden.bs.toast', () => node.remove());
    toast.show();
}

function openLoginPopup(provider) {
    const url = `/login/${provider}`;
    // Abre uma nova janela para o fluxo OAuth
    window.open(url, 'OAuth', 'width=800,height=600');
}


async function checkUserStatus() {
    const userSessionEl = document.getElementById('user-session');
    try {
        const data = await api('/api/me');
        if (data.logged_in) {
            userSessionEl.innerHTML = `
                <div class="d-flex align-items-center justify-content-center gap-2">
                    <img src="${data.user.picture}" alt="${data.user.name}" width="32" height="32" class="rounded-circle">
                    <span class="fw-semibold">${data.user.name}</span>
                    <button id="btn-logout" class="btn btn-sm btn-outline-dark">Sair</button>
                </div>
            `;
            document.getElementById('btn-logout').addEventListener('click', async () => {
                await api('/logout', { method: 'POST' });
                window.location.reload();
            });
        } else {
            // A MUDANÇA É AQUI:
            userSessionEl.innerHTML = `
                <div class="d-flex align-items-center justify-content-center gap-3">
<!--                    <span>Login com</span>-->
                    <button id="btn-login-google" type="button" class="btn btn-google-icon" title="Login com Google">
                        <i class="bi bi-google"></i>
                    </button>
                </div>
            `;
            document.getElementById('btn-login-google').addEventListener('click', () => openLoginPopup('google'));
        }
    } catch (err) {
        console.error("Erro ao verificar status do usuário:", err);
        userSessionEl.innerHTML = '<p class="text-danger">Não foi possível conectar.</p>';
    }
}

async function onReport() {
    if (!state.partidaEmAndamento || !state.currentContextId) {
        showToast({title: 'Ação inválida', text: 'Não há uma rodada ativa para reportar.', variant: 'warning'});
        return;
    }

    const confirmed = confirm(
        'Você gostaria de enviar esta palavra/contexto para análise?\n\n' +
        `Palavra: ${state.currentWord}\n` +
        `ID do Contexto: ${state.currentContextId}`
    );

    if (confirmed) {
        try {
            await api('/api/reportar-palavra', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ context_id: state.currentContextId }),
            });
            showToast({
                title: 'Obrigado!',
                text: 'A palavra foi enviada para análise e não aparecerá em jogos futuros.',
                variant: 'success'
            });
        } catch (err) {
            console.error('❌ reportar falhou:', err);
            showToast({title: 'Erro', text: err.message, variant: 'danger'});
        }
    }
}

// Função para buscar e renderizar o leaderboard
async function renderLeaderboard() {
    const leaderboardSection = document.getElementById('leaderboard-section');
    const listEl = document.getElementById('leaderboard-list');
    try {
        const data = await api('/api/leaderboard');
        if (data.leaderboard && data.leaderboard.length > 0) {
            let html = '<ul class="list-group">';
            data.leaderboard.forEach(player => {
                html += `
                    <li class="list-group-item d-flex justify-content-between align-items-center">
                        <div class="d-flex align-items-center gap-3">
                            <span class="fw-bold">${player.rank}.</span>
                            <img src="${player.picture}" alt="${player.name}" width="32" height="32" class="rounded-circle">
                            <span>${player.name}</span>
                        </div>
                        <span class="badge bg-warning text-dark rounded-pill">${player.score}</span>
                    </li>
                `;
            });
            html += '</ul>';
            listEl.innerHTML = html;
            leaderboardSection.style.display = 'block';
        } else {
            leaderboardSection.style.display = 'none';
        }
    } catch (err) {
        console.error("Erro ao carregar leaderboard:", err);
        leaderboardSection.style.display = 'none';
    }
}

/* ===== Estado ===== */
const state = {
    tempoInicio: null,
    timerId: null,
    currentWord: '—',
    history: [],

    partidaInicio: null,
    totalTimerId: null,

    partidaEmAndamento: false,

    currentContextId: null,
    currentContextNumber: null,
};

/* ===== Cache DOM ===== */
let el = {};
let histListEl = null;
let historySection = null;

/* ===== HUD Tentativas ===== */
function setTentativasRestantes(n) {
    if (el.tentativas && Number.isFinite(n)) el.tentativas.textContent = String(n);
}

/* ===== API ===== */
async function api(url, options) {
    const res = await fetch(url, options);
    const body = await res.text();
    if (!res.ok) {
        let msg = `Erro HTTP ${res.status}`;
        try {
            const parsed = JSON.parse(body);
            msg = parsed?.detail || parsed?.erro || msg;
        } catch {
        }
        throw new Error(msg);
    }
    return JSON.parse(body || '{}');
}

/* ===== Timers (rodada) ===== */
function secondsElapsed() {
    if (!state.tempoInicio) return 0;
    return Math.floor((Date.now() - state.tempoInicio) / 1000);
}

function timePointsLeft() {
    const s = secondsElapsed();
    const penalty = Math.max(0, s - TIME_TOLERANCE);
    return Math.max(0, TIME_MAX_POINTS - penalty);
}

function updateTimeHUD() {
    if (!el.pontosTempo) return;
    const s = secondsElapsed();
    const pts = timePointsLeft();
    el.pontosTempo.textContent = `${s}s (${pts} pontos de tempo)`;
}

function startTimer() {
    stopTimer();
    updateTimeHUD();
    state.timerId = setInterval(updateTimeHUD, 1000);
}

function stopTimer() {
    if (state.timerId) {
        clearInterval(state.timerId);
        state.timerId = null;
    }
}

/* ===== Timer total da partida ===== */
function totalSecondsElapsed() {
    if (!state.partidaInicio) return 0;
    return Math.floor((Date.now() - state.partidaInicio) / 1000);
}

function fmtDuracao(total) {
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    const pad2 = (n) => String(n).padStart(2, '0');
    return h > 0 ? `${h}:${pad2(m)}:${pad2(s)}` : `${m}:${pad2(s)}`;
}

function updateTotalHUD() {
    if (el.tempoTotal) el.tempoTotal.textContent = fmtDuracao(totalSecondsElapsed());
}

function startTotalTimer() {
    stopTotalTimer();
    state.partidaInicio = Date.now();
    updateTotalHUD();
    if (el.tempoTotal) state.totalTimerId = setInterval(updateTotalHUD, 1000);
}

function stopTotalTimer() {
    if (state.totalTimerId) {
        clearInterval(state.totalTimerId);
        state.totalTimerId = null;
    }
}

/* ===== Histórico (acordeon) ===== */
function showHistory(show) {
    if (historySection) historySection.style.display = show ? 'block' : 'none';
}

function clearHistory() {
    state.history = [];
    renderHistory();
}

function startRoundHistory({round, word, tip, contextId, contextNumber}) {
    state.history.push({
        round, word, tip,
        attempts: [],
        finalScore: null,
        finalSeconds: null,
        contextId: contextId ?? null,
        contextNumber: contextNumber ?? null,
    });
    renderHistory();
}

function pushAttemptToHistory({answer, seconds}) {
    const item = state.history[state.history.length - 1];
    if (!item) return;
    const n = item.attempts.length + 1;
    item.attempts.push({n, answer, seconds});
    renderHistory();
}

function finalizeRoundHistory({score, seconds}) {
    const item = state.history[state.history.length - 1];
    if (!item) return;
    item.finalScore = Number(score) || 0;
    item.finalSeconds = Number(seconds) || 0;
    renderHistory();
}

/* ===== Render do histórico ===== */
// script.js

function renderHistory() {
    if (!histListEl) return;
    histListEl.innerHTML = '';

    // CORREÇÃO: A fonte da verdade para "jogo finalizado" é a classe no body.
    // Isso garante que, mesmo que a renderização aconteça um pouco antes,
    // a verificação para liberar as palavras relacionadas funcionará.
    const finished = document.body.classList.contains('game-finished');

    state.history.forEach((roundItem, idx) => {
        const accItem = document.createElement('div');
        accItem.className = 'accordion-item my-2';

        const headerId = `acc-h-${idx}`;
        const bodyId = `acc-b-${idx}`;

        const pontosVal = roundItem.finalScore;
        const pontosTxt = (pontosVal == null ? '—' : pontosVal);
        const badgeClass =
            (pontosVal == null) ? 'text-bg-light' :
                (pontosVal > 0) ? 'text-bg-success' : 'text-bg-danger';

        const secs = (roundItem.finalSeconds ?? '—');
        const tent = roundItem.attempts.length;
        const tipTxt = roundItem.tip || '—';

        accItem.innerHTML = `
      <h2 class="accordion-header" id="${headerId}">
        <button class="accordion-button collapsed py-2" type="button"
                data-bs-toggle="collapse" data-bs-target="#${bodyId}"
                aria-expanded="false" aria-controls="${bodyId}">
          <div class="w-100">
            <div class="d-flex justify-content-between py-1">
              <div><span class="fw-semibold">Rodada:</span> ${roundItem.round}</div>
              <div><span class="badge ${badgeClass}">${pontosTxt}</span></div>
            </div>
            <div class="d-flex justify-content-between py-1">
              <div><span class="fw-semibold">Palavra:</span> ${roundItem.word}</div>
              <div><span class="badge text-bg-secondary">${secs}s</span></div>
            </div>
            <div class="d-flex justify-content-between py-1">
              <div>${tipTxt}</div>
              <div><span class="badge text-bg-dark">${tent} / 5</span></div>
            </div>
          </div>
        </button>
      </h2>
      <div id="${bodyId}" class="accordion-collapse collapse" aria-labelledby="${headerId}" data-bs-parent="#hist-list">
        <div class="accordion-body p-0"></div>
      </div>
    `;

        const body = accItem.querySelector('.accordion-body');

        /* Tentativas */
        const attId = `att-${idx}`;
        const tentativas = document.createElement('div');
        tentativas.className = 'card border-0 rounded-0 bg-body-secondary mb-0';
        tentativas.innerHTML = `
      <div class="card-header bg-transparent py-2 px-3">
        <div role="button" class="fw-semibold" style="cursor:pointer"
             data-bs-toggle="collapse" data-bs-target="#${attId}"
             aria-controls="${attId}" aria-expanded="false">
          Tentativas
        </div>
      </div>
      <div id="${attId}" class="collapse">
        <div class="card-body py-3 px-2">
          <div class="list-group list-group-flush"></div>
        </div>
      </div>
    `;
        const lst = tentativas.querySelector('.list-group');
        for (let i = 1; i <= 5; i++) {
            const att = roundItem.attempts.find(a => a.n === i);
            const line = document.createElement('div');
            line.className = 'list-group-item d-flex justify-content-between py-2 px-2';
            line.innerHTML = `
        <div>Tentativa ${i} — ${att ? (att.answer || '—') : '—'}</div>
        <div class="text-muted small">${att && Number.isFinite(att.seconds) ? `${att.seconds}s` : ''}</div>
      `;
            lst.appendChild(line);
        }
        body.appendChild(tentativas);

        /* Palavras relacionadas (lazy) */
        const relId = `rel-${idx}`;
        const rel = document.createElement('div');
        rel.className = 'card border-0 rounded-0 mt-0 bg-light';
        rel.innerHTML = `
      <div class="card-header bg-transparent py-2 px-3">
        <div class="fw-semibold" role="button"
             data-bs-toggle="collapse" data-bs-target="#${relId}"
             aria-controls="${relId}" aria-expanded="false"
             style="cursor:pointer; user-select:none">
          Palavras relacionadas
        </div>
      </div>
      <div id="${relId}" class="collapse">
        <div class="card-body small text-muted">Carregando…</div>
      </div>
    `;
        const relCollapse = rel.querySelector(`#${relId}`);
        relCollapse.addEventListener('show.bs.collapse', async () => {
            const relBody = relCollapse.querySelector('.card-body');
            // CORREÇÃO: A checagem agora é feita pela classe no body
            if (!document.body.classList.contains('game-finished')) {
                relBody.textContent = 'Disponível ao final do jogo.';
                return;
            }
            if (relCollapse.dataset.loaded === '1') return;

            try {
                if (!roundItem.contextId) throw new Error('ID do contexto não encontrado.');
                const res = await api(`/contexto/${roundItem.contextId}`);
                const words = res.related_words || [];
                const wrap = document.createElement('div');
                wrap.className = 'd-flex flex-wrap rel-chips gap-3';
                if (words.length === 0) {
                    wrap.textContent = 'Sem palavras relacionadas neste contexto.';
                } else {
                    words.forEach(w => {
                        const chip = document.createElement('span');
                        chip.className = 'badge rounded-pill text-bg-light border';
                        chip.textContent = w;
                        wrap.appendChild(chip);
                    });
                }
                relBody.className = 'card-body pt-2 px-3';
                relBody.innerHTML = '';
                relBody.appendChild(wrap);
                relCollapse.dataset.loaded = '1';
            } catch (err) {
                console.error('Falha ao carregar relacionadas:', err);
                relBody.className = 'card-body text-danger small';
                relBody.textContent = err.message || 'Erro ao carregar palavras relacionadas.';
            }
        });

        body.appendChild(rel);
        histListEl.appendChild(accItem);
    });

    if (historySection) historySection.style.display = state.history.length > 0 ? 'block' : 'none';
}

/* ===== UI helpers / page state ===== */
function syncPageState() {
    const playing = el.gameInfo && getComputedStyle(el.gameInfo).display !== 'none';
    const over = el.gameOver && getComputedStyle(el.gameOver).display !== 'none';
    document.body.classList.toggle('is-playing', playing);
    document.body.classList.toggle('show-restart', over);
    if (el.reportContainer) el.reportContainer.style.display = playing ? 'block' : 'none';

}

function showGame() {
    el.gameInfo.style.display = 'block';
    syncPageState();
}

function hideGame() {
    el.gameInfo.style.display = 'none';
    syncPageState();
}

function showEnd() {
    el.gameOver.style.display = 'block';
    document.body.classList.add('game-finished');           // libera “relacionadas”
    syncPageState();
}

function hideEnd() {
    el.gameOver.style.display = 'none';
    syncPageState();
}

function showStart() {
    el.btnIniciar && (el.btnIniciar.style.display = 'block');
}

function hideStart() {
    el.btnIniciar && (el.btnIniciar.style.display = 'none');
}

/* ===== Render da rodada ===== */
function renderRound(data) {
    const rodada = data.rodada ?? 0;
    const total = data.pontuacao_total ?? 0;
    const palavra = data.palavra_principal ?? '—';
    const ctx = data.contexto_da_rodada || {};

    showGame();
    el.rodada.textContent = String(rodada);
    el.total.textContent = String(total);

    el.principal.innerHTML = '';
    const word = document.createElement('span');
    word.className = 'word';
    word.textContent = palavra;
    el.principal.append(word);

    el.contextosBox.innerHTML = '';
    const tip = String(ctx.context_tip ?? '—');
    const p = document.createElement('p');
    p.className = 'alert alert-secondary text-center mb-3';
    p.textContent = tip;
    el.contextosBox.appendChild(p);

    state.currentWord = palavra;
    state.currentContextId =
        ctx?.antonyms_context_id ?? ctx?.context_id ?? ctx?.id ?? ctx?.contextId ?? ctx?.ctx_id ?? null;
    state.currentContextNumber = ctx?.context_number ?? null;

    startRoundHistory({
        round: rodada,
        word: palavra,
        tip,
        contextId: state.currentContextId,
        contextNumber: state.currentContextNumber,
    });

    setTentativasRestantes(data.tentativas_restantes ?? 5);
    state.tempoInicio = Date.now();
    el.input.value = '';
    startTimer();
}

/* ===== Handlers ===== */
let starting = false;

async function onStart() {
    if (starting) return;
    starting = true;

    if (el.btnIniciar) {
        el.btnIniciar.disabled = true;
        el.btnIniciar.textContent = 'Carregando...';
    }

    // reset visual
    hideGame();
    hideEnd();
    clearHistory();
    showHistory(false);
    document.body.classList.remove('game-finished');
    document.body.classList.add('has-started');
    document.body.classList.remove('show-restart');

    try {
        const data = await api('/iniciar_partida', {method: 'POST'});
        if (data.status === 'sucesso') {
            state.partidaEmAndamento = true;
            startTotalTimer();
            renderRound(data);
            hideStart();
        } else {
            alert(data.erro || 'Resposta inesperada do servidor.');
            showStart();
        }
    } catch (err) {
        console.error('❌ iniciar_partida falhou:', err);
        alert(err.message || 'Erro ao iniciar a partida.');
        showStart();
    } finally {
        starting = false;
        if (el.btnIniciar) {
            el.btnIniciar.disabled = false;
            el.btnIniciar.textContent = 'Iniciar Partida';
        }
    }
}

async function onSubmit(evt) {
    evt.preventDefault();

    const answer = el.input.value.trim().toLowerCase();
    const secs = secondsElapsed();

    try {
        const data = await api('/submeter_resposta', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({palavra_jogador: answer, tempo_em_segundos: secs}),
        });

        if (data.status === 'mesma_rodada') {
            setTentativasRestantes(data.tentativas_restantes);
            showToast({
                title: '❌ Resposta incorreta',
                text: `Tentativas restantes: ${data.tentativas_restantes}.`,
                variant: 'danger',
                delay: 3000
            });
            pushAttemptToHistory({answer, seconds: secs});
            el.input.value = '';
            el.input.focus();
            return;
        }

        if ('acertou' in data) {
            showToast({
                title: data.acertou ? '✅ Você acertou!' : '❌ Resposta incorreta',
                text: `Pontos desta rodada: ${data.pontuacao_rodada ?? 0}. Acertos: ${data.rodadas_acertadas ?? 0}.`,
                variant: data.acertou ? 'success' : 'danger',
                delay: 3500,
            });
            pushAttemptToHistory({answer, seconds: secs});
            finalizeRoundHistory({score: data.pontuacao_rodada ?? 0, seconds: secs});
        }

        if (data.status === 'proxima_rodada') {
            stopTimer();
            renderRound(data);
        } else if (data.status === 'fim') {
            stopTimer();
            state.partidaEmAndamento = false;
            hideGame();
            showEnd();
            const totalSecs = totalSecondsElapsed();
            stopTotalTimer();
            if (el.duracaoFinal) el.duracaoFinal.textContent = fmtDuracao(totalSecs);
            if (el.finalScore) el.finalScore.textContent = data.pontuacao_final;

            document.body.classList.add('game-finished'); // Garante que as respostas podem ser vistas
            renderLeaderboard();
        } else {
            alert(data.erro || 'Resposta inesperada do servidor.');
        }
    } catch (err) {
        console.error('❌ submeter_resposta falhou:', err);
        alert(err.message || 'Erro ao submeter a resposta.');
    }
}

async function onSkip() {
    const secs = secondsElapsed();

    try {
        const data = await api('/submeter_resposta', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({palavra_jogador: '', tempo_em_segundos: secs}),
        });

        pushAttemptToHistory({answer: '(pulado)', seconds: secs});
        finalizeRoundHistory({score: 0, seconds: secs});

        showToast({
            title: '⏭️ Rodada pulada',
            text: `Acertos: ${data.rodadas_acertadas ?? 0}.`,
            variant: 'warning',
            delay: 2500
        });

        if (data.status === 'proxima_rodada') {
            stopTimer();
            renderRound(data);
        } else if (data.status === 'fim') {
            stopTimer();
            state.partidaEmAndamento = false;
            hideGame();
            showEnd();
            const totalSecs = totalSecondsElapsed();
            stopTotalTimer();
            if (el.duracaoFinal) el.duracaoFinal.textContent = fmtDuracao(totalSecs);
            if (el.finalScore) el.finalScore.textContent = data.pontuacao_final;

            document.body.classList.add('game-finished'); // <-- Libera a visualização das respostas
            renderLeaderboard();
        } else {
            alert(data.erro || 'Resposta inesperada do servidor.');
        }
    } catch (err) {
        console.error('❌ pularRodada falhou:', err);
        alert(err.message || 'Erro ao pular a rodada.');
    }
}

/* ===== Mobile/iOS: viewport & teclado ===== */
function setVH() {
    const vh = window.innerHeight * 0.01;
    document.documentElement.style.setProperty('--vh', `${vh}px`);
}

function updateKB() {
    const vv = window.visualViewport;
    if (!vv) return;
    const kb = Math.max(0, window.innerHeight - vv.height - vv.offsetTop);
    document.documentElement.style.setProperty('--kb', `${kb}px`);
    document.body.classList.toggle('kb-open', kb > 60);
}

/* ===== Init UI ===== */
function initUI() {
    el = {
        btnIniciar: document.getElementById('btn-iniciar'),
        btnReiniciar: document.getElementById('btn-reiniciar'),
        btnReiniciar2: document.getElementById('btn-reiniciar2'),
        btnPular: document.getElementById('btn-pular'),
        btnReportar: document.getElementById('btn-reportar'),

        gameInfo: document.getElementById('game-info'),
        gameOver: document.getElementById('game-over'),

        form: document.getElementById('form-resposta'),
        input: document.getElementById('input-resposta'),

        rodada: document.getElementById('rodada-atual'),
        total: document.getElementById('pontuacao-total'),
        feedback: document.getElementById('feedback'),
        principal: document.getElementById('palavra-principal'),
        contextosBox: document.getElementById('contextos-container'),
        pontosTempo: document.getElementById('pontos-tempo'),

        finalScore: document.getElementById('pontuacao-final'),
        tentativas: document.getElementById('tentativas-restantes'),

        tempoTotal: document.getElementById('tempo-total'),
        duracaoFinal: document.getElementById('duracao-final'),
    };

    // fallback se não tiver #duracao-final inicialmente
    if (!el.duracaoFinal && el.finalScore && el.finalScore.parentElement) {
        const pDur = document.createElement('p');
        pDur.className = 'mb-3';
        pDur.innerHTML = 'Duração da partida: <span id="duracao-final" class="badge text-bg-secondary"></span>';
        el.finalScore.parentElement.insertAdjacentElement('afterend', pDur);
        el.duracaoFinal = pDur.querySelector('#duracao-final');
    }

    histListEl = document.getElementById('hist-list');
    historySection = document.getElementById('history-section');
    showHistory(false);

    // Eventos
    el.btnIniciar?.addEventListener('click', onStart);
    el.btnReiniciar?.addEventListener('click', onStart);
    el.btnReiniciar2?.addEventListener('click', onStart);
    el.btnPular?.addEventListener('click', onSkip);
    el.form?.addEventListener('submit', onSubmit);
    el.btnReportar?.addEventListener('click', onReport);

    // Observar mudanças de visibilidade do jogo/fim para atualizar classes do body
    const syncObs = () => syncPageState();
    new MutationObserver(syncObs).observe(document.getElementById('game-info'), {
        attributes: true,
        attributeFilter: ['style', 'class']
    });
    new MutationObserver(syncObs).observe(document.getElementById('game-over'), {
        attributes: true,
        attributeFilter: ['style', 'class']
    });
    window.addEventListener('resize', syncPageState);
    syncPageState();

    // Marca que começou ao clicar em iniciar (esconde Ajuda)
    el.btnIniciar?.addEventListener('click', () => {
        document.body.classList.add('has-started');
    });

    // iOS viewport/teclado
    setVH();
    window.addEventListener('resize', setVH);
    if (window.visualViewport) {
        window.visualViewport.addEventListener('resize', updateKB);
        window.visualViewport.addEventListener('scroll', updateKB);
        updateKB();
    }

    // Foco no input: garante visibilidade
    el.input?.addEventListener('focus', () => {
        setTimeout(() => el.input.scrollIntoView({block: 'center', behavior: 'smooth'}), 120);
    });

    console.log('✅ UI inicializada');
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initUI);
} else {
    initUI();
}


let vp = document.querySelector('meta[name="viewport"]');
  if (!vp) { vp = document.createElement('meta'); vp.name = 'viewport'; document.head.appendChild(vp); }
  vp.setAttribute('content', 'width=device-width, initial-scale=1, viewport-fit=cover, maximum-scale=1, user-scalable=no');

const ORIGINAL = vp.getAttribute('content') || 'width=device-width, initial-scale=1';

function lockZoom() {
    // aplica somente no iOS
    const isiOS = /iP(hone|od|ad)/.test(navigator.platform) ||
        (navigator.userAgent.includes('Mac') && 'ontouchend' in document);
    if (!isiOS) return;
    // evita duplicar parâmetros
    const clean = ORIGINAL
        .replace(/,\s*maximum-scale=[^,]+/, '')
        .replace(/,\s*user-scalable=[^,]+/, '');
    vp.setAttribute('content', `${clean}, maximum-scale=1, user-scalable=no`);
}

function unlockZoom() {
    vp.setAttribute('content', ORIGINAL);
}

// trava ao focar, libera ao desfocar
document.addEventListener('focusin', (e) => {
    if (e.target.matches('input, textarea, select')) lockZoom();
}, true);
document.addEventListener('focusout', (e) => {
    if (e.target.matches('input, textarea, select')) unlockZoom();
}, true);

// garantia extra quando o teclado fecha
window.addEventListener('orientationchange', unlockZoom);
window.addEventListener('pageshow', unlockZoom);

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
        initUI();
        checkUserStatus();
        renderLeaderboard();
    });
} else {
    initUI();
    checkUserStatus();
    renderLeaderboard();
}
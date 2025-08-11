/* =========================================================
 * Jogo de Antônimos — Frontend
 * =======================================================*/
console.log('⚙️ script.js carregado no DOM');

/* Tempo (por rodada) */
const TIME_MAX_POINTS = 500;
const TIME_TOLERANCE = 3;

/* Toast (Bootstrap) */
function showToast({title = '', text = '', variant = 'primary', delay = 3500} = {}) {
    const isMobile = window.matchMedia('(max-width: 576px)').matches;

    // cria/pega container
    const container = document.getElementById('toastContainer') || (() => {
        const el = document.createElement('div');
        el.id = 'toastContainer';
        document.body.appendChild(el);
        return el;
    })();

    if (isMobile) {
        // rodapé, centralizado, respeita notch e sobrepõe (grid 1/1)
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
        container.className = ''; // remove classes do bootstrap
    } else {
        // topo/direita no desktop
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

    // insere primeiro (mais nova por cima)
    container.insertBefore(node, container.firstChild);

    // leve "cascata" no mobile (sobrepostas com offset)
    if (isMobile) {
        const count = container.querySelectorAll('.toast').length - 1; // 0 = topo da pilha
        node.style.margin = '0';
        node.style.transform = `translateY(-${count * 8}px)`;
    }

    const toast = new bootstrap.Toast(node, {autohide: true, delay});
    node.addEventListener('hidden.bs.toast', () => node.remove());
    toast.show();
}

/* Estado (frontend) */
const state = {
    tempoInicio: null,
    timerId: null,
    currentWord: '—',
    history: [],
    partidaInicio: null,
    totalTimerId: null,

    // flag da partida (controla acordeon)
    partidaEmAndamento: false,

    // contexto atual (para histórico/acordeon)
    currentContextId: null,
    currentContextNumber: null,
};

/* Cache DOM */
let el = {};
let histListEl = null;
let historySection = null;

/* HUD tentativas */
function setTentativasRestantes(n) {
    if (el.tentativas && Number.isFinite(n)) {
        el.tentativas.textContent = String(n);
    }
}

/* ---------- Init robusto ---------- */
function initUI() {
    el = {
        btnIniciar: document.getElementById('btn-iniciar'),
        btnReiniciar: document.getElementById('btn-reiniciar'),
        btnPular: document.getElementById('btn-pular'),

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

        // Relógio total (opcional em tempo real)
        tempoTotal: document.getElementById('tempo-total'),
        // Duração no fim do jogo
        duracaoFinal: document.getElementById('duracao-final')
    };

    // Se não existir o span de duração final, cria um abaixo da pontuação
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

    if (el.btnIniciar) el.btnIniciar.addEventListener('click', onStart);
    if (el.btnReiniciar) el.btnReiniciar.addEventListener('click', onStart);
    if (el.btnPular) el.btnPular.addEventListener('click', onSkip);
    if (el.form) el.form.addEventListener('submit', onSubmit);

    console.log('✅ UI inicializada');
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initUI);
} else {
    initUI();
}

/* ---------- API util ---------- */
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

/* ---------- Cronômetro por rodada ---------- */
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
    const s = secondsElapsed();
    const pts = timePointsLeft();
    if (el.pontosTempo) el.pontosTempo.textContent = `${s}s (${pts} pontos de tempo)`;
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

/* ---------- Relógio total da partida ---------- */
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
    if (el.tempoTotal) {
        el.tempoTotal.textContent = fmtDuracao(totalSecondsElapsed());
    }
}

function startTotalTimer() {
    stopTotalTimer();
    state.partidaInicio = Date.now();
    updateTotalHUD();
    if (el.tempoTotal) {
        state.totalTimerId = setInterval(updateTotalHUD, 1000);
    }
}

function stopTotalTimer() {
    if (state.totalTimerId) {
        clearInterval(state.totalTimerId);
        state.totalTimerId = null;
    }
}

/* ---------- Histórico ---------- */
function showHistory(show) {
    if (historySection) historySection.style.display = show ? 'block' : 'none';
}

function clearHistory() {
    state.history = [];
    renderHistory();
}

function addHistoryEntry({word, answer, seconds, score, correct, contextId, contextNumber}) {
    state.history.push({word, answer, seconds, score, correct, contextId, contextNumber});
    renderHistory();
}

function renderHistory() {
    if (!histListEl) return;
    histListEl.innerHTML = '';

    const finished = !state.partidaEmAndamento;

    state.history.forEach((item, idx) => {
        const li = document.createElement('li');
        li.className = 'list-group-item';

        // header (grid 1fr | auto)
        const header = document.createElement('div');
        header.className = 'hist-header';

        if (finished) {
            // ✅ pós-jogo: botão que abre o acordeon
            const collapseId = `relwords-${idx}`;

            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'hist-toggle btn btn-link';
            btn.setAttribute('data-bs-toggle', 'collapse');
            btn.setAttribute('data-bs-target', `#${collapseId}`);
            btn.setAttribute('aria-expanded', 'false');
            btn.setAttribute('aria-controls', collapseId);
            btn.innerHTML = `
        <div class="fw-semibold">${item.word}</div>
        <div class="text-muted">Resp.: ${item.answer || '—'} · Tempo: ${item.seconds}s</div>
      `;

            const badge = document.createElement('div');
            badge.className = 'hist-badge';
            badge.innerHTML = `<span class="badge ${item.correct ? 'text-bg-success' : 'text-bg-danger'}">${item.score} pts</span>`;

            header.append(btn, badge);

            // corpo colapsável (com fallback por main_word/context_number)
            const collapse = document.createElement('div');
            collapse.className = 'collapse';
            collapse.id = collapseId;
            collapse.dataset.contextId = item.contextId || '';
            collapse.dataset.mainWord = item.word || '';
            collapse.dataset.contextNumber = (item.contextNumber ?? '').toString();

            const body = document.createElement('div');
            body.className = 'hist-body small text-muted';
            body.textContent = 'Toque para carregar as related words…';
            collapse.appendChild(body);

            // lazy load
            collapse.addEventListener('show.bs.collapse', async () => {
                if (collapse.dataset.loaded === '1') return;

                const body = collapse.querySelector('.hist-body');
                const ctxId = collapse.dataset.contextId;
                const main = collapse.dataset.mainWord;
                const num = collapse.dataset.contextNumber;

                body.className = 'hist-body small text-muted';
                body.textContent = 'Carregando…';

                try {
                    let words = [];

                    // 1) tentar pelo ID do contexto (se existir)
                    if (ctxId) {
                        const res1 = await api(`/contexto/${ctxId}`);
                        words = (res1.contexto && res1.contexto.related_words) || [];
                    }

                    // 2) senão, tentar pelo par (main_word, context_number)
                    if ((!words || words.length === 0) && main && num) {
                        const res2 = await api(`/related_words?main_word=${encodeURIComponent(main)}&context_number=${encodeURIComponent(num)}`);
                        words = res2.related_words || [];
                    }

                    // ⛔ nada de fallback “qualquer contexto da palavra”
                    if (!words || words.length === 0) {
                        body.className = 'hist-body text-muted small';
                        body.textContent = 'Sem contexto desta rodada.';
                        collapse.dataset.loaded = '1';
                        return;
                    }

                    const wrap = document.createElement('div');
                    wrap.className = 'd-flex flex-wrap gap-2';
                    words.forEach(w => {
                        const chip = document.createElement('span');
                        chip.className = 'badge rounded-pill text-bg-light border';
                        chip.textContent = w;
                        wrap.appendChild(chip);
                    });

                    body.className = 'hist-body';
                    body.innerHTML = '';
                    body.appendChild(wrap);
                    collapse.dataset.loaded = '1';
                } catch (e) {
                    body.className = 'hist-body text-danger small';
                    body.textContent = 'Erro ao carregar related words.';
                }
            });


            li.append(header, collapse);

        } else {
            // ⛔ durante o jogo: só texto, sem clique/colapse
            const left = document.createElement('div');
            left.className = 'hist-toggle';
            left.innerHTML = `
        <div class="fw-semibold">${item.word}</div>
        <div class="text-muted">Resp.: ${item.answer || '—'} · Tempo: ${item.seconds}s</div>
        <div class="small text-muted">Related words disponíveis ao fim da partida.</div>
      `;

            const badge = document.createElement('div');
            badge.className = 'hist-badge';
            badge.innerHTML = `<span class="badge ${item.correct ? 'text-bg-success' : 'text-bg-danger'}">${item.score} pts</span>`;

            header.append(left, badge);
            li.append(header);
        }

        histListEl.appendChild(li);
    });

    // mostra/oculta seção
    if (historySection) {
        historySection.style.display = state.history.length > 0 ? 'block' : 'none';
    }
}

/* ---------- UI helpers ---------- */
function setMobilePlayingLayout(on) {
    document.body.classList.toggle('playing-mobile', !!on);
}

function showGame() {
    el.gameInfo.style.display = 'block';
    setMobilePlayingLayout(true);
}

function hideGame() {
    el.gameInfo.style.display = 'none';
}

function showEnd() {
    el.gameOver.style.display = 'block';
    setMobilePlayingLayout(true);
}

function hideEnd() {
    el.gameOver.style.display = 'none';
}

function showStart() {
    if (el.btnIniciar) el.btnIniciar.style.display = 'block';
    setMobilePlayingLayout(false);
}

function hideStart() {
    if (el.btnIniciar) el.btnIniciar.style.display = 'none';
}

/* ---------- Render da rodada ---------- */
function renderRound(data) {
    const rodada = data.rodada ?? 0;
    const total = data.pontuacao_total ?? 0;
    const palavra = data.palavra_principal ?? '—';
    const ctx = data.contexto_da_rodada || {};

    showGame();
    el.rodada.textContent = String(rodada);
    el.total.textContent = String(total);

    // "Palavra principal:" + quebra de linha + palavra em negrito
    el.principal.innerHTML = '';
    const label = document.createElement('span');
    label.textContent = 'Palavra principal:';
    const word = document.createElement('span');
    word.className = 'word';
    word.textContent = palavra;
    el.principal.append(label, word);

    el.contextosBox.innerHTML = '';
    const tip = (ctx.context_tip ?? '—').toString();
    const p = document.createElement('p');
    p.className = 'alert alert-secondary text-center mb-3';
    p.textContent = `Dica: ${tip}`;
    el.contextosBox.appendChild(p);

    state.currentWord = palavra;

    // ID se existir + número do contexto (para fallback)
    state.currentContextId =
        ctx?.antonyms_context_id ??
        ctx?.context_id ??
        ctx?.id ??
        ctx?.contextId ??
        ctx?.ctx_id ??
        null;

    state.currentContextNumber = ctx?.context_number ?? null;

    console.debug('🎯 contexto da rodada', {
        ctx,
        currentContextId: state.currentContextId,
        currentContextNumber: state.currentContextNumber
    });

    setTentativasRestantes(data.tentativas_restantes ?? 5);
    state.tempoInicio = Date.now();
    el.input.value = '';
    startTimer();
}

/* ---------- Handlers ---------- */
let starting = false;

async function onStart() {
    if (starting) return;
    starting = true;

    // feedback no botão
    if (el.btnIniciar) {
        el.btnIniciar.disabled = true;
        el.btnIniciar.textContent = 'Carregando...';
    }

    hideGame();
    hideEnd();
    clearHistory();
    showHistory(false);

    try {
        const data = await api('/iniciar_partida', {method: 'POST'});
        if (data.status === 'sucesso') {
            state.partidaEmAndamento = true; // ⚑ agora jogando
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
            body: JSON.stringify({
                palavra_jogador: answer,
                tempo_em_segundos: secs,
            }),
        });

        // errou mas ainda tem tentativa
        if (data.status === 'mesma_rodada') {
            setTentativasRestantes(data.tentativas_restantes);
            showToast({
                title: '❌ Resposta incorreta',
                text: `Tente novamente. Tentativas restantes: ${data.tentativas_restantes}.`,
                variant: 'danger',
                delay: 3000,
            });
            // histórico da tentativa (0 pts)
            addHistoryEntry({
                word: state.currentWord,
                answer,
                seconds: secs,
                score: 0,
                correct: false,
                contextId: state.currentContextId,
                contextNumber: state.currentContextNumber,
            });

            el.input.value = '';
            el.input.focus();
            return;
        }

        // acerto/erro definitivo da rodada
        if ('acertou' in data) {
            showToast({
                title: data.acertou ? '✅ Você acertou!' : '❌ Resposta incorreta',
                text: `Pontos desta rodada: ${data.pontuacao_rodada ?? 0}. ` +
                    `Acertos até agora: ${data.rodadas_acertadas ?? 0}.`,
                variant: data.acertou ? 'success' : 'danger',
                delay: 3500,
            });
            // histórico com pontos reais da rodada
            addHistoryEntry({
                word: state.currentWord,
                answer,
                seconds: secs,
                score: data.pontuacao_rodada ?? 0,
                correct: !!data.acertou,
                contextId: state.currentContextId,
                contextNumber: state.currentContextNumber,
            });
        }

        if (data.status === 'proxima_rodada') {
            stopTimer();
            renderRound(data);
        } else if (data.status === 'fim') {
            stopTimer();
            state.partidaEmAndamento = false; // ⚑ terminou
            hideGame();
            showEnd();

            // Finaliza o relógio total e mostra no card
            const totalSecs = totalSecondsElapsed();
            stopTotalTimer();
            if (el.duracaoFinal) {
                el.duracaoFinal.textContent = fmtDuracao(totalSecs);
            }

            el.finalScore.textContent = data.pontuacao_final;

            // re-render para habilitar acordeons
            renderHistory();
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
            body: JSON.stringify({
                palavra_jogador: '',
                tempo_em_segundos: secs,
            }),
        });

        // histórico do pulo
        addHistoryEntry({
            word: state.currentWord,
            answer: '(pulado)',
            seconds: secs,
            score: 0,
            correct: false,
            contextId: state.currentContextId,
            contextNumber: state.currentContextNumber,
        });

        showToast({
            title: '⏭️ Rodada pulada',
            text: `Sem pontos nesta rodada. Acertos até agora: ${data.rodadas_acertadas ?? 0}.`,
            variant: 'warning',
            delay: 2500,
        });

        if (data.status === 'proxima_rodada') {
            stopTimer();
            renderRound(data);
        } else if (data.status === 'fim') {
            stopTimer();
            state.partidaEmAndamento = false; // ⚑ terminou
            hideGame();
            showEnd();

            const totalSecs = totalSecondsElapsed();
            stopTotalTimer();
            if (el.duracaoFinal) {
                el.duracaoFinal.textContent = fmtDuracao(totalSecs);
            }

            el.finalScore.textContent = data.pontuacao_final;

            // re-render para habilitar acordeons
            renderHistory();
        } else {
            alert(data.erro || 'Resposta inesperada do servidor.');
        }
    } catch (err) {
        console.error('❌ pularRodada falhou:', err);
        alert(err.message || 'Erro ao pular a rodada.');
    }
}

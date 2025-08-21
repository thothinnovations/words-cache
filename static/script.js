/* =========================================================
 * Jogo de Antônimos — Frontend (script.js) - Versão Final
 * Lógica de telas separadas, modal e placar corrigidos.
 * =======================================================*/
console.log('⚙️ script.js carregado');

/* ===== Config ===== */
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
            position: 'fixed', left: '50%', transform: 'translateX(-50%)',
            bottom: 'calc(env(safe-area-inset-bottom, 0px) + 12px)',
            width: 'min(480px, calc(100% - 24px))', display: 'grid',
            gridTemplateAreas: '"stack"', zIndex: 2000, padding: 0, pointerEvents: 'none',
        });
        container.className = '';
    } else {
        container.className = 'toast-container position-fixed top-0 end-0 p-3';
        Object.assign(container.style, {zIndex: 2000, pointerEvents: 'none'});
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
      <div class="toast-body text-start">${title ? `<div class="fw-bold mb-1">${title}</div>` : ''}${text || ''}</div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Fechar"></button>
    </div>`;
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
    window.open(`/login/${provider}`, 'OAuth', 'width=800,height=600');
}

async function checkUserStatus() {
    const userSessionEl = document.getElementById('user-session');
    if (!userSessionEl) return;
    try {
        const data = await api('/api/me');
        if (data.logged_in) {
            userSessionEl.style.display = 'block';
            userSessionEl.innerHTML = `
                <div class="d-flex align-items-center justify-content-center gap-2">
                    <img src="${data.user.picture}" alt="${data.user.name}" width="32" height="32" class="rounded-circle">
                    <span class="fw-semibold">${data.user.name}</span>
                    <button id="btn-logout" class="btn btn-sm btn-outline-dark">Sair</button>
                </div>`;
            document.getElementById('btn-logout').addEventListener('click', async () => {
                await api('/logout', {method: 'POST'});
                window.location.reload();
            });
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
    const confirmed = confirm(`Você gostaria de enviar esta palavra/contexto para análise?\n\nPalavra: ${state.currentWord}\nID do Contexto: ${state.currentContextId}`);
    if (confirmed) {
        try {
            await api('/api/reportar-palavra', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({context_id: state.currentContextId}),
            });
            showToast({title: 'Obrigado!', text: 'A palavra foi enviada para análise.', variant: 'success'});
        } catch (err) {
            showToast({title: 'Erro', text: err.message, variant: 'danger'});
        }
    }
}

async function renderLeaderboard() {
    const leaderboardContentEl = document.getElementById('leaderboard-content');
    if (!leaderboardContentEl) return;
    try {
        const data = await api('/api/leaderboard');
        const userStatus = await api('/api/me');
        if (data.leaderboard && data.leaderboard.length > 0) {
            let html = '<ul class="list-group list-group-flush">';
            // CORREÇÃO CRÍTICA: O CÓDIGO ABAIXO ESTAVA FALTANDO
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
            leaderboardContentEl.innerHTML = html;
        } else if (!userStatus.logged_in) {
            leaderboardContentEl.innerHTML = `
                <div class="text-center p-3 bg-light rounded-3 mt-3">
                    <p class="mb-2 fw-semibold">Faça login para salvar sua pontuação e participar do ranking!</p>
                    <div class="d-flex justify-content-center gap-2">
                        <button onclick="openLoginPopup('google')" class="btn btn-google-icon" title="Login com Google"><i class="bi bi-google"></i></button>
                    </div>
                </div>`;
        } else {
            leaderboardContentEl.innerHTML = '<p class="text-center text-muted small mt-3">Ainda não há pontuações. Seja o primeiro!</p>';
        }
    } catch (err) {
        console.error("Erro ao carregar leaderboard:", err);
        leaderboardContentEl.innerHTML = '<p class="text-danger text-center">Não foi possível carregar o placar.</p>';
    }
}

/* ===== Estado do Jogo ===== */
const state = {
    partidaEmAndamento: false, tempoInicio: null, timerId: null, currentWord: '—',
    history: [], partidaInicio: null, totalTimerId: null,
    currentContextId: null, proximaRodadaData: null,
};

let el = {};
let endRoundModal = null;

/* ===== Funções Auxiliares ===== */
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

function secondsElapsed() {
    return state.tempoInicio ? Math.floor((Date.now() - state.tempoInicio) / 1000) : 0;
}

function updateTimeHUD() {
    if (!el.pontosTempo) return;
    const s = secondsElapsed();
    const penalty = Math.max(0, s - TIME_TOLERANCE);
    const pts = Math.max(0, TIME_MAX_POINTS - penalty);
    el.pontosTempo.textContent = `${s}s (${pts} pontos)`;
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

function totalSecondsElapsed() {
    return state.partidaInicio ? Math.floor((Date.now() - state.partidaInicio) / 1000) : 0;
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
    state.totalTimerId = setInterval(updateTotalHUD, 1000);
}

function stopTotalTimer() {
    if (state.totalTimerId) {
        clearInterval(state.totalTimerId);
        state.totalTimerId = null;
    }
}

function clearHistory() {
    state.history = [];
    if (el.histList) el.histList.innerHTML = '';
}

function startRoundHistory(data) {
    state.history.push({attempts: [], finalScore: null, finalSeconds: null, ...data});
}

function pushAttemptToHistory(data) {
    const item = state.history[state.history.length - 1];
    if (!item) return;
    const n = item.attempts.length + 1;
    item.attempts.push({n, ...data});
}

function finalizeRoundHistory(data) {
    const item = state.history[state.history.length - 1];
    if (!item) return;
    item.finalScore = Number(data.score) || 0;
    item.finalSeconds = Number(data.seconds) || 0;
}

function _norm_basic(s) {
    if (!s) return "";
    return s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
}

/* ===== LÓGICA DA TELA INTERMEDIÁRIA (MODAL) ===== */
async function showEndRoundModal(data) {
    const roundHistory = state.history[state.history.length - 1];
    if (!roundHistory) return;

    const scoreData = data.pontuacao_detalhada || {};
    el.modalScoreWord.textContent = scoreData.palavra || 0;
    el.modalScoreTime.textContent = scoreData.tempo || 0;
    el.modalScoreBonus.textContent = scoreData.bonus || 0;
    el.modalScoreTotal.textContent = data.pontuacao_rodada || 0;

    const userCorrectAnswer = data.acertou ? data.resposta_correta : null;
    el.modalAttemptsList.innerHTML = '';
    roundHistory.attempts.forEach(att => {
        const isCorrectAttempt = userCorrectAnswer && _norm_basic(att.answer) === _norm_basic(userCorrectAnswer);
        const icon = isCorrectAttempt ? '<i class="bi bi-check-circle-fill ms-2"></i>' : '<i class="bi bi-x-circle-fill ms-2"></i>';
        const itemClass = isCorrectAttempt ? 'is-correct' : 'is-incorrect';
        const item = document.createElement('li');
        item.className = `list-group-item d-flex justify-content-between align-items-center ${itemClass}`;
        item.innerHTML = `<span>${att.answer || '(pulado)'}</span> ${icon}`;
        el.modalAttemptsList.appendChild(item);
    });

    el.modalRelatedWords.innerHTML = '<span>Carregando...</span>';
    try {
        const relatedData = await api(`/contexto/${state.currentContextId}`);
        el.modalRelatedWords.innerHTML = '';
        (relatedData.related_words || []).forEach(word => {
            const chip = document.createElement('span');
            chip.className = 'chip';
            if (userCorrectAnswer && _norm_basic(word) === _norm_basic(userCorrectAnswer)) {
                chip.classList.add('user-correct-answer');
            }
            chip.textContent = word;
            el.modalRelatedWords.appendChild(chip);
        });
    } catch (err) {
        el.modalRelatedWords.innerHTML = '<span class="text-danger">Erro ao carregar palavras.</span>';
    }
    state.proximaRodadaData = data;
    endRoundModal.show();
}

function nextRoundHandler() {
    endRoundModal.hide();
    renderRound(state.proximaRodadaData);
}

/* ===== RENDERIZAÇÃO E CONTROLE DE TELAS ===== */
function renderRound(data) {
    el.rodada.textContent = data.rodada ?? 0;
    el.pontuacaoTotal.textContent = data.pontuacao_total ?? 0;
    el.palavraPrincipal.textContent = data.palavra_principal ?? '—';
    const ctx = data.contexto_da_rodada || {};
    const tip = String(ctx.context_tip ?? '—');
    el.contextosContainer.innerHTML = `<p class="alert alert-dica text-center mb-3">${tip}</p>`;
    state.currentWord = data.palavra_principal;
    state.currentContextId = ctx?.antonyms_context_id ?? null;
    startRoundHistory({round: data.rodada, word: data.palavra_principal, tip, contextId: state.currentContextId});
    el.tentativasRestantes.textContent = data.tentativas_restantes ?? 5;
    state.tempoInicio = Date.now();
    el.inputResposta.value = '';
    el.inputResposta.focus();
    startTimer();
}

/* ===== HANDLERS (AÇÕES DO USUÁRIO) ===== */
let starting = false;

async function onStart() {
    if (starting) return;
    starting = true;
    const btnText = el.btnIniciar.querySelector('.btn-text');
    const btnSpinner = el.btnIniciar.querySelector('.spinner-border');
    if (el.btnIniciar) {
        el.btnIniciar.disabled = true;
        if (btnText) btnText.style.display = 'none';
        if (btnSpinner) btnSpinner.classList.remove('d-none');
    }

    try {
        const data = await api('/iniciar_partida', {method: 'POST'});
        state.partidaEmAndamento = true;

        el.initialScreen.style.display = 'none';
        el.gameOverScreen.style.display = 'none';
        el.gameScreen.style.display = 'block';

        clearHistory();
        startTotalTimer();
        renderRound(data);
    } catch (err) {
        showToast({title: 'Erro ao iniciar', text: err.message, variant: 'danger'});
        el.initialScreen.style.display = 'block'; // Mostra a tela inicial de volta em caso de erro
    } finally {
        starting = false;
        if (el.btnIniciar) {
            el.btnIniciar.disabled = false;
            if (btnText) btnText.style.display = 'inline';
            if (btnSpinner) btnSpinner.classList.add('d-none');
        }
    }
}

function onEndGame(data) {
    stopTimer();
    stopTotalTimer();
    state.partidaEmAndamento = false;

    el.gameScreen.style.display = 'none';
    el.gameOverScreen.style.display = 'block';

    el.pontuacaoFinal.textContent = data.pontuacao_final;
    el.duracaoFinal.textContent = fmtDuracao(totalSecondsElapsed());

    document.body.classList.add('game-finished');


    checkUserStatus();
    renderLeaderboard();

    try {
        (adsbygoogle = window.adsbygoogle || []).push({});
    } catch (e) {
        console.error("AdSense falhou em 'fim de jogo'.", e);
    }
}

async function onSubmit(evt) {
    evt.preventDefault();
    const answer = el.inputResposta.value.trim();
    const secs = secondsElapsed();

    el.btnEnviar.disabled = true;
    el.btnPular.disabled = true;

    try {
        const data = await api('/submeter_resposta', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({palavra_jogador: answer, tempo_em_segundos: secs}),
        });

        pushAttemptToHistory({answer: answer || '(pulado)', seconds: secs});

        if (data.status === 'mesma_rodada') {
            el.tentativasRestantes.textContent = data.tentativas_restantes;
            showToast({
                title: '❌ Resposta incorreta',
                text: `Tentativas restantes: ${data.tentativas_restantes}.`,
                variant: 'danger'
            });
            el.inputResposta.value = '';
            el.inputResposta.focus();
        } else if (data.status === 'proxima_rodada') {
            stopTimer();
            finalizeRoundHistory({score: data.pontuacao_rodada, seconds: secs});
            await showEndRoundModal(data);
        } else if (data.status === 'fim') {
            finalizeRoundHistory({score: data.pontuacao_rodada, seconds: secs});
            onEndGame(data);
        }
    } catch (err) {
        showToast({title: 'Erro', text: err.message, variant: 'danger'});
    } finally {
        el.btnEnviar.disabled = false;
        el.btnPular.disabled = false;
    }
}

async function onSkip() {
    el.inputResposta.value = '';
    await onSubmit(new Event('submit', {cancelable: true}));
}

/* ===== INICIALIZAÇÃO DA UI ===== */
function initUI() {
    el = {
        // Telas principais
        initialScreen: document.getElementById('initial-screen'),
        gameScreen: document.getElementById('game-screen'),
        gameOverScreen: document.getElementById('game-over-screen'),

        // Botões
        btnIniciar: document.getElementById('btn-iniciar'),
        btnReiniciar: document.getElementById('btn-reiniciar'),
        btnPular: document.getElementById('btn-pular'),
        btnReportar: document.getElementById('btn-reportar'),
        btnProximaRodada: document.getElementById('btn-proxima-rodada'),
        btnEnviar: document.querySelector('#form-resposta button[type="submit"]'),

        // Seções e Divs
        userSession: document.getElementById('user-session'),
        leaderboardContainer: document.getElementById('leaderboard-container'),
        leaderboardContent: document.getElementById('leaderboard-content'),
        gameInfo: document.getElementById('game-info'),
        gameOver: document.getElementById('game-over'),
        form: document.getElementById('form-resposta'),
        inputResposta: document.getElementById('input-resposta'),
        rodada: document.getElementById('rodada-atual'),
        pontuacaoTotal: document.getElementById('pontuacao-total'),
        palavraPrincipal: document.getElementById('palavra-principal'),
        contextosContainer: document.getElementById('contextos-container'),
        pontosTempo: document.getElementById('pontos-tempo'),
        pontuacaoFinal: document.getElementById('pontuacao-final'),
        tentativasRestantes: document.getElementById('tentativas-restantes'),
        tempoTotal: document.getElementById('tempo-total'),
        duracaoFinal: document.getElementById('duracao-final'),
        histList: document.getElementById('hist-list'), modalFimRodada: document.getElementById('modal-fim-rodada'),

        historySection: document.getElementById('history-section'),

        // Elementos do Modal
        modalScoreWord: document.getElementById('modal-score-word'),
        modalScoreTime: document.getElementById('modal-score-time'),
        modalScoreBonus: document.getElementById('modal-score-bonus'),
        modalScoreTotal: document.getElementById('modal-score-total'),
        modalAttemptsList: document.getElementById('modal-attempts-list'),
        modalRelatedWords: document.getElementById('modal-related-words'),
    };

    const modalElement = document.getElementById('modal-fim-rodada');
    if (modalElement) {
        endRoundModal = new bootstrap.Modal(modalElement, {keyboard: false, backdrop: 'static'});
    }

    el.btnIniciar?.addEventListener('click', onStart);
    el.btnReiniciar?.addEventListener('click', () => {
        el.gameOverScreen.style.display = 'none';
        el.initialScreen.style.display = 'block';
        // As funções de checkUserStatus e renderLeaderboard já foram chamadas no fim do jogo,
        // então a tela inicial já estará atualizada.
    });
    el.btnPular?.addEventListener('click', onSkip);
    el.form?.addEventListener('submit', onSubmit);
    el.btnReportar?.addEventListener('click', onReport);

    el.modalFimRodada?.addEventListener('click', (e) => {
        // Garante que o clique não foi no botão de fechar ou de reportar
        if (!e.target.closest('button')) {
            nextRoundHandler();
        }
    });

    el.btnProximaRodada?.addEventListener('click', nextRoundHandler);

    console.log('✅ UI inicializada');
}

document.addEventListener('DOMContentLoaded', () => {
    initUI();
    checkUserStatus();
    renderLeaderboard();
    try {
        (adsbygoogle = window.adsbygoogle || []).push({});
    } catch (e) {
        console.error("AdSense falhou ao carregar o anúncio inicial.", e);
    }
});

// Polyfill e helpers de zoom para iOS
if (!HTMLFormElement.prototype.requestSubmit) {
    HTMLFormElement.prototype.requestSubmit = function (submitter) {
        if (submitter) {
            submitter.click();
        } else {
            const btn = this.querySelector('button[type="submit"]');
            btn && btn.click();
        }
    };
}
let vp = document.querySelector('meta[name="viewport"]');
if (!vp) {
    vp = document.createElement('meta');
    vp.name = 'viewport';
    document.head.appendChild(vp);
}
vp.setAttribute('content', 'width=device-width, initial-scale=1, viewport-fit=cover, maximum-scale=1, user-scalable=no');
const ORIGINAL_VP = vp.getAttribute('content') || 'width=device-width, initial-scale=1';

function lockZoom() {
    const isiOS = /iP(hone|od|ad)/.test(navigator.platform) || (navigator.userAgent.includes('Mac') && 'ontouchend' in document);
    if (!isiOS) return;
    const clean = ORIGINAL_VP.replace(/,\s*maximum-scale=[^,]+/, '').replace(/,\s*user-scalable=[^,]+/, '');
    vp.setAttribute('content', `${clean}, maximum-scale=1, user-scalable=no`);
}

function unlockZoom() {
    vp.setAttribute('content', ORIGINAL_VP);
}

document.addEventListener('focusin', (e) => {
    if (e.target.matches('input, textarea, select')) lockZoom();
}, true);
document.addEventListener('focusout', (e) => {
    if (e.target.matches('input, textarea, select')) unlockZoom();
}, true);
window.addEventListener('orientationchange', unlockZoom);
window.addEventListener('pageshow', unlockZoom);
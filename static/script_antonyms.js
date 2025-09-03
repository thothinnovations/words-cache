   "use strict";

// =========================================================
//  Jogo de Antônimos — Script Dedicado
// =========================================================
const GAME = 'antonyms';
console.log(`⚙️ Jogo de ${GAME} carregado.`);

const routes = {
    iniciar: '/iniciar_partida',
    submeter: '/submeter_resposta',
    pular: '/pular',
    contexto: (id) => `/contexto/${id}`,
    logout: '/logout',
    reportar: '/api/reportar-palavra',
    leaderboard: '/api/leaderboard',
};

/* ===== Config ===== */
const TIME_MAX_POINTS = 500;
const TIME_TOLERANCE = 3;

/* ===== Toast (Bootstrap) ===== */

/* global bootstrap */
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

/* ===== Estado do Jogo ===== */
const state = {
    partidaEmAndamento: false,
    tempoInicio: null,
    timerId: null,
    partidaInicio: null,
    totalTimerId: null,
    currentWord: '—',
    currentContextId: null,
    proximaRodadaData: null,
    history: [],
};

let el = {};
let endRoundModal = null;

/* ===== Helpers ===== */
async function api(url, options) {
    const res = await fetch(url, options);
    const body = await res.text();
    if (!res.ok) {
        let msg = `Erro HTTP ${res.status}`;
        try {
            msg = JSON.parse(body)?.detail || JSON.parse(body)?.erro || msg;
        } catch {
        }
        throw new Error(msg);
    }
    return JSON.parse(body || '{}');
}

function secondsElapsed() {
    return state.tempoInicio ? Math.floor((Date.now() - state.tempoInicio) / 1000) : 0;
}

function totalSecondsElapsed() {
    return state.partidaInicio ? Math.floor((Date.now() - state.partidaInicio) / 1000) : 0;
}

function fmtDuracao(total) {
    const h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60), s = total % 60;
    const pad2 = (n) => String(n).padStart(2, '0');
    return h > 0 ? `${h}:${pad2(m)}:${pad2(s)}` : `${m}:${pad2(s)}`;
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
    s = s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
    s = s.replace(/[^a-z0-9\s]+/gi, " ").replace(/\s+/g, " ").trim();
    return s;
}

/* ===== Modal da rodada ===== */
async function showEndRoundModal(data) {
    const roundHistory = state.history[state.history.length - 1];
    if (!roundHistory) return;

    const scoreData = data.pontuacao_detalhada || {};
    if (el.modalScoreWord) el.modalScoreWord.textContent = scoreData.palavra || 0;
    if (el.modalScoreTime) el.modalScoreTime.textContent = scoreData.tempo || 0;
    if (el.modalScoreBonus) el.modalScoreBonus.textContent = scoreData.bonus || 0;
    if (el.modalScoreTotal) el.modalScoreTotal.textContent = data.pontuacao_rodada || 0;
    if (el.modalPalavraPrincipal) el.modalPalavraPrincipal.textContent = state.currentWord || '—';


    const userCorrectAnswer = data.acertou ? data.resposta_correta : null;

    if (el.modalAttemptsList) el.modalAttemptsList.innerHTML = '';
    roundHistory.attempts.forEach(att => {
        const isCorrectAttempt = userCorrectAnswer && _norm_basic(att.answer) === _norm_basic(userCorrectAnswer);
        const icon = isCorrectAttempt ? '<i class="bi bi-check-circle-fill ms-2"></i>' : '<i class="bi bi-x-circle-fill ms-2"></i>';
        const itemClass = isCorrectAttempt ? 'is-correct' : 'is-incorrect';
        const item = document.createElement('li');
        item.className = `list-group-item d-flex justify-content-between align-items-center ${itemClass}`;
        item.innerHTML = `<span>${att.answer || '(pulado)'}</span> ${icon}`;
        if (el.modalAttemptsList) el.modalAttemptsList.appendChild(item);
    });

    if (el.modalRelatedWords) el.modalRelatedWords.innerHTML = '<span>Carregando...</span>';
    try {
        const relatedData = await api(routes.contexto(state.currentContextId));
        if (el.modalRelatedWords) el.modalRelatedWords.innerHTML = '';
        (relatedData.related_words || []).forEach(word => {
            const chip = document.createElement('span');
            chip.className = 'chip';
            if (userCorrectAnswer && _norm_basic(word) === _norm_basic(userCorrectAnswer)) chip.classList.add('user-correct-answer');
            chip.textContent = word;
            if (el.modalRelatedWords) el.modalRelatedWords.appendChild(chip);
        });
    } catch (err) {
        if (el.modalRelatedWords) el.modalRelatedWords.innerHTML = '<span class="text-danger">Erro ao carregar palavras.</span>';
    }
    state.proximaRodadaData = data;
    if (endRoundModal) endRoundModal.show();
}

function nextRoundHandler() {
    const modalElement = document.getElementById('modal-fim-rodada');
    const nextData = state.proximaRodadaData;
    if (!nextData || !modalElement) return;
    modalElement.addEventListener('hidden.bs.modal', () => {
        if (nextData.status === 'fim') onEndGame(nextData);
        else renderRound(nextData);
    }, {once: true});
    if (endRoundModal) endRoundModal.hide();
}

/* ===== Render & fluxo ===== */
function renderRound(data) {
    if (!data) return;
    if (el.rodada) el.rodada.textContent = data.rodada ?? 0;
    if (el.pontuacaoTotal) el.pontuacaoTotal.textContent = data.pontuacao_total ?? 0;
    if (el.palavraPrincipal) el.palavraPrincipal.textContent = data.palavra_principal ?? '—';

    const ctx = data.contexto_da_rodada || {};
    const tip = String(ctx.context_tip ?? '—');
    if (el.contextosContainer) el.contextosContainer.innerHTML = `<p class="alert alert-dica text-center mb-3">${tip}</p>`;
    state.currentWord = data.palavra_principal;

    // Lógica específica para Antônimos
    state.currentContextId = ctx?.antonyms_context_id ?? ctx?.id ?? null;

    startRoundHistory({round: data.rodada, word: data.palavra_principal, tip, contextId: state.currentContextId});
    if (el.tentativasRestantes) el.tentativasRestantes.textContent = data.tentativas_restantes ?? 5;
    state.tempoInicio = Date.now();
    if (el.inputResposta) {
        el.inputResposta.value = '';
        el.inputResposta.focus();
    }
    startTimer();
}

/* ===== Handlers ===== */
let starting = false;

async function onStart() {
    if (starting) return;
    starting = true;
    const btnText = el.btnIniciar?.querySelector('.btn-text');
    const btnSpinner = el.btnIniciar?.querySelector('.spinner-border');
    if (el.btnIniciar) {
        el.btnIniciar.disabled = true;
        if (btnText) btnText.style.display = 'none';
        if (btnSpinner) btnSpinner.classList.remove('d-none');
    }
    try {
        const data = await api(routes.iniciar, {method: 'POST'});
        state.partidaEmAndamento = true;
        if (el.initialScreen) el.initialScreen.style.display = 'none';
        if (el.gameOverScreen) el.gameOverScreen.style.display = 'none';
        if (el.gameScreen) el.gameScreen.style.display = 'block';
        clearHistory();
        startTotalTimer();
        renderRound(data);
    } catch (err) {
        showToast({title: 'Erro ao iniciar', text: err.message, variant: 'danger'});
        if (el.initialScreen) el.initialScreen.style.display = 'block';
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
    if (el.gameScreen) el.gameScreen.style.display = 'none';
    if (el.gameOverScreen) el.gameOverScreen.style.display = 'block';
    if (el.pontuacaoFinal) el.pontuacaoFinal.textContent = data.pontuacao_final ?? 0;
    if (el.duracaoFinal) el.duracaoFinal.textContent = fmtDuracao(totalSecondsElapsed());
    document.body.classList.add('game-finished');
    window.renderLeaderboard?.();
}

async function onSubmit(evt) {
    evt.preventDefault();
    const answer = (el.inputResposta?.value || '').trim();
    const secs = secondsElapsed();
    if (!answer) {
        showToast({title: 'Atenção', text: 'Digite uma resposta ou clique em Pular.', variant: 'warning'});
        return;
    }
    el.btnEnviar && (el.btnEnviar.disabled = true);
    el.btnPular && (el.btnPular.disabled = true);
    try {
        const data = await api(routes.submeter, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({palavra_jogador: answer, tempo_em_segundos: secs}),
        });
        pushAttemptToHistory({answer, seconds: secs});
        if (data.status === 'mesma_rodada') {
            if (el.tentativasRestantes) el.tentativasRestantes.textContent = data.tentativas_restantes;
            showToast({
                title: '❌ Resposta incorreta',
                text: `Tentativas restantes: ${data.tentativas_restantes}.`,
                variant: 'danger'
            });
            if (el.inputResposta) {
                el.inputResposta.value = '';
                el.inputResposta.focus();
            }
            return;
        }
        stopTimer();
        finalizeRoundHistory({score: data.pontuacao_rodada, seconds: secs});
        await showEndRoundModal(data);
    } catch (err) {
        showToast({title: 'Erro', text: err.message, variant: 'danger'});
    } finally {
        el.btnEnviar && (el.btnEnviar.disabled = false);
        el.btnPular && (el.btnPular.disabled = false);
    }
}

async function onSkip() {
    if (!state.partidaEmAndamento) return;
    const secs = secondsElapsed();
    el.btnPular && (el.btnPular.disabled = true);
    el.btnEnviar && (el.btnEnviar.disabled = true);
    try {
        const data = await api(routes.pular, {method: 'POST'});
        pushAttemptToHistory({answer: '(pulado)', seconds: secs});
        stopTimer();
        finalizeRoundHistory({score: data.pontuacao_rodada || 0, seconds: secs});
        await showEndRoundModal(data);
    } catch (err) {
        showToast({title: 'Erro', text: err.message, variant: 'danger'});
    } finally {
        el.btnPular && (el.btnPular.disabled = false);
        el.btnEnviar && (el.btnEnviar.disabled = false);
        if (el.inputResposta) {
            el.inputResposta.value = '';
            el.inputResposta.focus();
        }
    }
}

async function onReport() {
    if (!state.partidaEmAndamento || !state.currentContextId) {
        showToast({title: 'Ação inválida', text: 'Não há uma rodada ativa para reportar.', variant: 'warning'});
        return;
    }
    const ok = confirm(`Você gostaria de enviar esta palavra/contexto para análise?\n\nPalavra: ${state.currentWord}\nID do Contexto: ${state.currentContextId}`);
    if (!ok) return;
    try {
        await api(routes.reportar, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({context_id: state.currentContextId}),
        });
        showToast({title: 'Obrigado!', text: 'A rodada foi enviada para análise.', variant: 'success'});
    } catch (err) {
        showToast({title: 'Erro', text: err.message, variant: 'danger'});
    }
}

/* ===== UI init ===== */
function initUI() {
    el = {
        initialScreen: document.getElementById('initial-screen'),
        gameScreen: document.getElementById('game-screen'),
        gameOverScreen: document.getElementById('game-over-screen'),
        btnIniciar: document.getElementById('btn-iniciar'),
        btnReiniciar: document.getElementById('btn-reiniciar'),
        btnPular: document.getElementById('btn-pular'),
        btnProximaRodada: document.getElementById('btn-proxima-rodada'),
        btnEnviar: document.querySelector('#form-resposta button[type="submit"]'),
        btnReportar: document.getElementById('btn-reportar'),
        form: document.getElementById('form-resposta'),
        inputResposta: document.getElementById('input-resposta'),
        rodada: document.getElementById('rodada-atual'),
        pontuacaoTotal: document.getElementById('pontuacao-total'),
        palavraPrincipal: document.getElementById('palavra-principal'),
        contextosContainer: document.getElementById('contextos-container'),
        pontosTempo: document.getElementById('pontos-tempo'),
        tentativasRestantes: document.getElementById('tentativas-restantes'),
        pontuacaoFinal: document.getElementById('pontuacao-final'),
        duracaoFinal: document.getElementById('duracao-final'),
        tempoTotal: document.getElementById('tempo-total'),
        histList: document.getElementById('hist-list'),
        modalFimRodada: document.getElementById('modal-fim-rodada'),
        modalScoreWord: document.getElementById('modal-score-word'),
        modalScoreTime: document.getElementById('modal-score-time'),
        modalScoreBonus: document.getElementById('modal-score-bonus'),
        modalScoreTotal: document.getElementById('modal-score-total'),
        modalAttemptsList: document.getElementById('modal-attempts-list'),
        modalRelatedWords: document.getElementById('modal-related-words'),
        modalPalavraPrincipal: document.getElementById('modal-palavra-principal'),

    };

    if (el.modalFimRodada) {
        endRoundModal = new bootstrap.Modal(el.modalFimRodada, {keyboard: false, backdrop: 'static'});
    }

    el.btnIniciar?.addEventListener('click', onStart);
    el.btnReiniciar?.addEventListener('click', () => {
        if (el.gameOverScreen) el.gameOverScreen.style.display = 'none';
        if (el.initialScreen) el.initialScreen.style.display = 'block';
    });
    el.btnPular?.addEventListener('click', onSkip);
    el.form?.addEventListener('submit', onSubmit);
    el.btnReportar?.addEventListener('click', onReport);
    el.btnProximaRodada?.addEventListener('click', nextRoundHandler);
    el.modalFimRodada?.addEventListener('click', (e) => {
        if (!e.target.closest('button')) nextRoundHandler();
    });

    // Lógica de Login específica para esta página
    const btnGoogle = document.querySelector('button[onclick*="openLoginPopup"]');
    if (btnGoogle) {
        btnGoogle.removeAttribute('onclick');
        btnGoogle.addEventListener('click', (ev) => {
            ev.preventDefault();
            openLoginPopup('google', '/');
        });
    }

    // Logout
    const logoutButton = document.getElementById('btn-logout');
    if (logoutButton) {
        logoutButton.addEventListener('click', async () => {
            await api(routes.logout, {method: 'POST'});
            window.location.reload();
        });
    }
}

function openLoginPopup(provider, next = '/') {
    const nextUrl = encodeURIComponent(next);
    const w = 520, h = 650;
    const y = window.top.outerHeight / 2 + window.top.screenY - (h / 2);
    const x = window.top.outerWidth / 2 + window.top.screenX - (w / 2);
    window.open(`/login/${provider}?next=${nextUrl}`, 'google_oauth_popup',
        `popup=yes,width=${w},height=${h},top=${y},left=${x}`);
}

/* ===== Leaderboard ===== */
async function renderLeaderboard() {
    const initial = document.getElementById('leaderboard-content');
    const finalEl = document.getElementById('leaderboard-final');
    let items = null;
    try {
        const resp = await api(routes.leaderboard);
        items = resp?.leaderboard || [];
    } catch (err) {
        console.error('Erro ao carregar leaderboard:', err);
    }
    await renderLeaderboardInto(initial, items);
    await renderLeaderboardInto(finalEl, items);
};

async function renderLeaderboardInto(container, items) {
    if (!container) return;
    if (!items) {
        container.innerHTML = '<div class="text-muted">Carregando…</div>';
        return;
    }
    if (!items.length) {
        container.innerHTML = '<div class="text-muted">Sem pontuações ainda.</div>';
        return;
    }
    const esc = (s) => String(s || '').replace(/[&<>"']/g, (m) => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    }[m]));
    container.innerHTML = items.map(({rank, name, picture, score}) => `
    <div class="d-flex align-items-center justify-content-between py-1 border-bottom">
      <div class="d-flex align-items-center">
        <span class="badge text-bg-secondary me-2" style="width:2.2rem">${rank}</span>
        ${picture ? `<img src="${esc(picture)}" alt="" style="width:28px;height:28px;border-radius:50%;object-fit:cover" class="me-2">` : ''}
        <strong>${esc(name || 'Jogador Anônimo')}</strong>
      </div>
      <span class="fw-bold">${score}</span>
    </div>
  `).join('');
}

window.renderLeaderboard = renderLeaderboard;

/* ===== Boot ===== */
document.addEventListener('DOMContentLoaded', () => {
    initUI();
    window.renderLeaderboard?.();
});
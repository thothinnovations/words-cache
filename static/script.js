/* =========================================================
 * Jogo de Antônimos — Frontend
 * =======================================================*/
console.log('⚙️ script.js carregado no DOM');

/* Tempo */
const TIME_MAX_POINTS = 500;
const TIME_TOLERANCE  = 3;

/* Toast (Bootstrap) */
function showToast({ title = '', text = '', variant = 'primary', delay = 3500 } = {}) {
  const container = document.getElementById('toastContainer') || (() => {
    const el = document.createElement('div');
    el.id = 'toastContainer';
    el.className = 'toast-container position-fixed top-0 end-0 p-3';
    el.style.zIndex = '1100';
    document.body.appendChild(el);
    return el;
  })();

  const node = document.createElement('div');
  node.className = `toast align-items-center text-bg-${variant} border-0 shadow`;
  node.setAttribute('role', 'status');
  node.setAttribute('aria-live', 'polite');
  node.setAttribute('aria-atomic', 'true');
  node.innerHTML = `
    <div class="d-flex">
      <div class="toast-body text-start">
        ${title ? `<div class="fw-bold mb-1">${title}</div>` : ''}${text || ''}
      </div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Fechar"></button>
    </div>
  `;
  container.appendChild(node);
  const toast = new bootstrap.Toast(node, { autohide: true, delay });
  node.addEventListener('hidden.bs.toast', () => node.remove());
  toast.show();
}

/* Estado (frontend) */
const state = {
  tempoInicio: null,
  timerId: null,
  currentWord: '—',
  history: [], // {word, answer, seconds, score, correct}
};

/* Cache DOM */
let el = {};
let histListEl = null;
let historySection = null;

function setTentativasRestantes(n) {
  if (el.tentativas && Number.isFinite(n)) {
    el.tentativas.textContent = String(n);
  }
}

/* Init */
document.addEventListener('DOMContentLoaded', () => {
  el = {
    btnIniciar:   document.getElementById('btn-iniciar'),
    btnReiniciar: document.getElementById('btn-reiniciar'),
    btnPular:     document.getElementById('btn-pular'),

    gameInfo:     document.getElementById('game-info'),
    gameOver:     document.getElementById('game-over'),

    form:         document.getElementById('form-resposta'),
    input:        document.getElementById('input-resposta'),

    rodada:       document.getElementById('rodada-atual'),
    total:        document.getElementById('pontuacao-total'),
    feedback:     document.getElementById('feedback'),
    principal:    document.getElementById('palavra-principal'),
    contextosBox: document.getElementById('contextos-container'),
    pontosTempo:  document.getElementById('pontos-tempo'),

    finalScore:   document.getElementById('pontuacao-final'),
    tentativas:   document.getElementById('tentativas-restantes'),
  };
  histListEl     = document.getElementById('hist-list');
  historySection = document.getElementById('history-section');
  showHistory(false);

  el.btnIniciar?.addEventListener('click', onStart);
  el.btnReiniciar?.addEventListener('click', onStart);
  el.btnPular?.addEventListener('click', onSkip);
  el.form?.addEventListener('submit', onSubmit);
});

/* API util */
async function api(url, options) {
  const res  = await fetch(url, options);
  const body = await res.text();
  if (!res.ok) {
    let msg = `Erro HTTP ${res.status}`;
    try {
      const parsed = JSON.parse(body);
      msg = parsed?.detail || parsed?.erro || msg;
    } catch {}
    throw new Error(msg);
  }
  return JSON.parse(body || '{}');
}

/* Cronômetro */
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
  const s   = secondsElapsed();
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

/* Histórico */
function showHistory(show) {
  if (historySection) historySection.style.display = show ? 'block' : 'none';
}
function clearHistory() {
  state.history = [];
  renderHistory();
}
function addHistoryEntry({ word, answer, seconds, score, correct }) {
  state.history.push({ word, answer, seconds, score, correct });
  renderHistory();
}
function renderHistory() {
  if (!histListEl) return;
  histListEl.innerHTML = '';
  state.history.forEach(item => {
    const li = document.createElement('li');
    li.className = 'list-group-item d-flex justify-content-between align-items-start';

    const left = document.createElement('div');
    left.className = 'me-3';
    left.innerHTML = `
      <div class="fw-semibold">${item.word}</div>
      <div class="text-muted">Resp.: ${item.answer || '—'} · Tempo: ${item.seconds}s</div>
    `;

    const right = document.createElement('div');
    right.className = 'text-end';
    right.innerHTML = `
      <span class="badge ${item.correct ? 'text-bg-success' : 'text-bg-danger'}">${item.score} pts</span>
    `;

    li.appendChild(left);
    li.appendChild(right);
    histListEl.appendChild(li);
  });
}

/* UI helpers */
function showGame()  { el.gameInfo.style.display = 'block'; }
function hideGame()  { el.gameInfo.style.display = 'none';  }
function showEnd()   { el.gameOver.style.display = 'block'; }
function hideEnd()   { el.gameOver.style.display = 'none';  }
function showStart() { if (el.btnIniciar) el.btnIniciar.style.display = 'block'; }
function hideStart() { if (el.btnIniciar) el.btnIniciar.style.display = 'none';  }

function renderRound(data) {
  const rodada  = data.rodada ?? 0;
  const total   = data.pontuacao_total ?? 0;
  const palavra = data.palavra_principal ?? '—';
  const ctx     = data.contexto_da_rodada || {};

  showGame();
  el.rodada.textContent    = String(rodada);
  el.total.textContent     = String(total);
  el.principal.textContent = `Palavra principal: ${palavra}`;

  el.contextosBox.innerHTML = '';
  const tip = (ctx.context_tip ?? '—').toString();
  const p   = document.createElement('p');
  p.className = 'alert alert-secondary text-center mb-3';
  p.textContent = `Dica: ${tip}`;
  el.contextosBox.appendChild(p);

  // palavra corrente para o histórico
  state.currentWord = palavra;

  // tentativas e tempo
  setTentativasRestantes(data.tentativas_restantes ?? 5);
  state.tempoInicio = Date.now();
  el.input.value = '';
  startTimer();
}

/* Handlers */
async function onStart() {
  hideGame(); hideEnd(); hideStart();
  clearHistory(); showHistory(true);

  try {
    const data = await api('/iniciar_partida', { method: 'POST' });
    if (data.status === 'sucesso') {
      renderRound(data);
    } else {
      alert(data.erro || 'Resposta inesperada do servidor.');
      showStart(); showHistory(false);
    }
  } catch (err) {
    console.error('❌ iniciar_partida falhou:', err);
    alert(err.message || 'Erro ao iniciar a partida.');
    showStart(); showHistory(false);
  }
}

async function onSubmit(evt) {
  evt.preventDefault();

  const answer = el.input.value.trim().toLowerCase();
  const secs   = secondsElapsed();

  try {
    const data = await api('/submeter_resposta', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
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
        text:  `Tente novamente. Tentativas restantes: ${data.tentativas_restantes}.`,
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
      });
      el.input.value = '';
      el.input.focus();
      return;
    }

    // acerto/erro definitivo da rodada
    if ('acertou' in data) {
      showToast({
        title: data.acertou ? '✅ Você acertou!' : '❌ Resposta incorreta',
        text:  `Pontos desta rodada: ${data.pontuacao_rodada ?? 0}. ` +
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
      });
    }

    if (data.status === 'proxima_rodada') {
      stopTimer();
      renderRound(data);
    } else if (data.status === 'fim') {
      stopTimer();
      hideGame();
      showEnd();
      el.finalScore.textContent = data.pontuacao_final;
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
      headers: { 'Content-Type': 'application/json' },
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
    });

    showToast({
      title: '⏭️ Rodada pulada',
      text:  `Sem pontos nesta rodada. Acertos até agora: ${data.rodadas_acertadas ?? 0}.`,
      variant: 'warning',
      delay: 2500,
    });

    if (data.status === 'proxima_rodada') {
      stopTimer();
      renderRound(data);
    } else if (data.status === 'fim') {
      stopTimer();
      hideGame();
      showEnd();
      el.finalScore.textContent = data.pontuacao_final;
    } else {
      alert(data.erro || 'Resposta inesperada do servidor.');
    }
  } catch (err) {
    console.error('❌ pularRodada falhou:', err);
    alert(err.message || 'Erro ao pular a rodada.');
  }
}

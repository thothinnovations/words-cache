/* =========================================================
 * Jogo de Antônimos — Frontend (script.js)
 * - Histórico por RODADA com acordeon:
 *   1) Resumo (sempre visível)
 *   2) Tentativas (collapse, pode abrir a qualquer momento)
 *   3) Palavras relacionadas (collapse, só no fim do jogo)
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

/* Estado (frontend) */
const state = {
  tempoInicio: null,
  timerId: null,
  currentWord: '—',
  history: [],             // 1 item POR RODADA
  partidaInicio: null,
  totalTimerId: null,

  // controla se a partida ainda está rolando
  partidaEmAndamento: false,

  // contexto atual (para lazy-load no acordeon)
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
    btnReiniciar2: document.getElementById('btn-reiniciar2'),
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
    restartBottom: document.getElementById('restart-bottom'),

    finalScore: document.getElementById('pontuacao-final'),
    tentativas: document.getElementById('tentativas-restantes'),

    tempoTotal: document.getElementById('tempo-total'),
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

  histListEl = document.getElementById('hist-list'); // <div class="accordion">
  historySection = document.getElementById('history-section');
  showHistory(false);
  showBottomRestart(false);

  if (el.btnIniciar) el.btnIniciar.addEventListener('click', onStart);
  if (el.btnReiniciar) el.btnReiniciar.addEventListener('click', onStart);
  if (el.btnReiniciar2) el.btnReiniciar2.addEventListener('click', onStart);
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
    } catch { /* noop */ }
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
    state.totalTimerId = setInterval(updateTimeHUD, 1000);
  }
}

function stopTotalTimer() {
  if (state.totalTimerId) {
    clearInterval(state.totalTimerId);
    state.totalTimerId = null;
  }
}

/* ---------- Histórico (novo formato / acordeon) ---------- */
// item de history = {
//   round: number,
//   word: string,
//   tip: string,
//   attempts: [{ n, answer, seconds }],
//   finalScore: number|null,
//   finalSeconds: number|null,
//   contextId: string|number|null,
//   contextNumber: number|null
// }

function showHistory(show) {
  if (historySection) historySection.style.display = show ? 'block' : 'none';
}

function clearHistory() {
  state.history = [];
  renderHistory();
}

function startRoundHistory({round, word, tip, contextId, contextNumber}) {
  state.history.push({
    round,
    word,
    tip,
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

/* ======================
   RENDER DO HISTÓRICO
   ======================*/
function renderHistory() {
  if (!histListEl) return;
  histListEl.innerHTML = '';

  const finished = !state.partidaEmAndamento;

  state.history.forEach((roundItem, idx) => {
    const accItem = document.createElement('div');
    accItem.className = 'accordion-item';

    const headerId = `acc-h-${idx}`;
    const bodyId   = `acc-b-${idx}`;

    const pontosVal  = roundItem.finalScore;
    const pontosTxt  = (pontosVal == null ? '—' : pontosVal);
    const badgeClass =
      (pontosVal == null) ? 'text-bg-light' :
      (pontosVal > 0)     ? 'text-bg-success' :
                            'text-bg-danger';

    const secs   = (roundItem.finalSeconds ?? '—');
    const tent   = roundItem.attempts.length;
    const tipTxt = roundItem.tip || '—';

    // Cabeçalho do acordeon = Resumo (3 linhas)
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
              <div><span class="fw-semibold">Dica:</span> ${tipTxt}</div>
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

    // --- Card 2: Tentativas ---
    const attId = `att-${idx}`;
    const tentativas = document.createElement('div');
    tentativas.className = 'card border-0 rounded-0 bg-body-secondary mb-0';
    tentativas.innerHTML = `
      <div class="card-header bg-transparent py-2 px-3">
        <div role="button"
             class="fw-semibold"
             style="cursor:pointer; text-decoration:none; color:inherit"
             data-bs-toggle="collapse"
             data-bs-target="#${attId}"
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

    // --- Card 3: Palavras relacionadas ---
    // (sempre no DOM; seu CSS esconde até o fim da partida)
    const relId = `rel-${idx}`;
    const rel = document.createElement('div');
    rel.className = 'card border-0 rounded-0 mt-0 bg-light';
    rel.innerHTML = `
      <div class="card-header bg-transparent py-2 px-3">
        <div class="fw-semibold"
             role="button"
             data-bs-toggle="collapse"
             data-bs-target="#${relId}"
             aria-controls="${relId}" aria-expanded="false"
             style="cursor:pointer; user-select:none; text-decoration:none; color:inherit">
          Palavras relacionadas
        </div>
      </div>
      <div id="${relId}" class="collapse">
        <div class="card-body small text-muted ">Carregando…</div>
      </div>
    `;

    const relCollapse = rel.querySelector(`#${relId}`);
    relCollapse.addEventListener('show.bs.collapse', async () => {
      const relBody = relCollapse.querySelector('.card-body');

      // se abrir antes do fim (em caso de CSS removido), dá o aviso
      if (!finished) {
        relBody.className = 'card-body small text-muted';
        relBody.textContent = 'Disponível ao final do jogo.';
        return;
      }
      if (relCollapse.dataset.loaded === '1') return;

      try {
        let words = [];
        if (roundItem.contextId) {
          const res1 = await api(`/contexto/${roundItem.contextId}`);
          words = (res1.contexto && res1.contexto.related_words) || [];
        }
        if ((!words || words.length === 0) && roundItem.word && roundItem.contextNumber != null) {
          const url = `/related_words?main_word=${encodeURIComponent(roundItem.word)}&context_number=${encodeURIComponent(roundItem.contextNumber)}`;
          const res2 = await api(url);
          words = res2.related_words || [];
        }

        const wrap = document.createElement('div');
        wrap.className = 'd-flex flex-wrap rel-chips gap-3';


        if (words.length === 0) {
          wrap.textContent = 'Sem palavras relacionadas neste contexto.';
        } else {
          words.forEach(w => {
            const chip = document.createElement('span');
            chip.className = 'badge rounded-pill text-bg-light border ';
            chip.textContent = w;
            wrap.appendChild(chip);
          });
        }
        relBody.className = 'card-body pt-2 px-3';
        relBody.innerHTML = '';
        relBody.appendChild(wrap);
        relCollapse.dataset.loaded = '1';
      } catch {
        relBody.className = 'card-body text-danger small';
        relBody.textContent = 'Erro ao carregar palavras relacionadas.';
      }
    });

    body.appendChild(rel);
    histListEl.appendChild(accItem);
  });

  if (historySection) {
    historySection.style.display = state.history.length > 0 ? 'block' : 'none';
  }
}

/* ---------- UI helpers ---------- */
function setMobilePlayingLayout(on) {
  document.body.classList.toggle('playing-mobile', !!on);
}

function showBottomRestart(show) {
  if (el.restartBottom) el.restartBottom.style.display = show ? 'block' : 'none';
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
  showBottomRestart(true);

  // habilita exibição das "Palavras relacionadas" via CSS
  document.body.classList.add('game-finished');

  // re-render garante que os listeners estejam prontos
  renderHistory();

  requestAnimationFrame(() => {
    el.restartBottom?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  });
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

  state.currentContextId =
      ctx?.antonyms_context_id ??
      ctx?.context_id ??
      ctx?.id ??
      ctx?.contextId ??
      ctx?.ctx_id ??
      null;

  state.currentContextNumber = ctx?.context_number ?? null;

  startRoundHistory({
    round: rodada,
    word: palavra,
    tip: tip,
    contextId: state.currentContextId,
    contextNumber: state.currentContextNumber,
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

  if (el.btnIniciar) {
    el.btnIniciar.disabled = true;
    el.btnIniciar.textContent = 'Carregando...';
  }

  // reset de estado visual
  showBottomRestart(false);
  hideGame();
  hideEnd();
  clearHistory();
  showHistory(false);
  document.body.classList.remove('game-finished'); // esconde "relacionadas"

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
      body: JSON.stringify({
        palavra_jogador: answer,
        tempo_em_segundos: secs,
      }),
    });

    if (data.status === 'mesma_rodada') {
      setTentativasRestantes(data.tentativas_restantes);
      showToast({
        title: '❌ Resposta incorreta',
        text: `Tente novamente. Tentativas restantes: ${data.tentativas_restantes}.`,
        variant: 'danger',
        delay: 3000,
      });
      pushAttemptToHistory({answer, seconds: secs});
      el.input.value = '';
      el.input.focus();
      return;
    }

    if ('acertou' in data) {
      showToast({
        title: data.acertou ? '✅ Você acertou!' : '❌ Resposta incorreta',
        text: `Pontos desta rodada: ${data.pontuacao_rodada ?? 0}. ` +
              `Acertos até agora: ${data.rodadas_acertadas ?? 0}.`,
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
      if (el.duracaoFinal) {
        el.duracaoFinal.textContent = fmtDuracao(totalSecs);
      }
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
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        palavra_jogador: '',
        tempo_em_segundos: secs,
      }),
    });

    pushAttemptToHistory({answer: '(pulado)', seconds: secs});
    finalizeRoundHistory({score: 0, seconds: secs});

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
      state.partidaEmAndamento = false;
      hideGame();
      showEnd();

      const totalSecs = totalSecondsElapsed();
      stopTotalTimer();
      if (el.duracaoFinal) {
        el.duracaoFinal.textContent = fmtDuracao(totalSecs);
      }
      el.finalScore.textContent = data.pontuacao_final;
    } else {
      alert(data.erro || 'Resposta inesperada do servidor.');
    }
  } catch (err) {
    console.error('❌ pularRodada falhou:', err);
    alert(err.message || 'Erro ao pular a rodada.');
  }
}

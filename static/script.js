console.log('⚙️ script.js carregado no DOM');

document.addEventListener('DOMContentLoaded', () => {
  const btnIniciar = document.getElementById('btn-iniciar');
  const btnReiniciar = document.getElementById('btn-reiniciar');
  const btnPular = document.getElementById('btn-pular');

  const gameInfo = document.getElementById('game-info');
  const gameOver = document.getElementById('game-over');
  const formResposta = document.getElementById('form-resposta');
  const inputResposta = document.getElementById('input-resposta');
  const rodadaAtualSpan = document.getElementById('rodada-atual');
  const pontuacaoTotalSpan = document.getElementById('pontuacao-total');
  const feedbackDiv = document.getElementById('feedback');
  const palavraPrincipalH3 = document.getElementById('palavra-principal');
  const contextosContainer = document.getElementById('contextos-container');
  const pontuacaoFinalSpan = document.getElementById('pontuacao-final');

  let tempoInicioRodada;
  let contextoAtual = null;

  btnIniciar.addEventListener('click', iniciarPartida);
  btnReiniciar.addEventListener('click', iniciarPartida);
  formResposta.addEventListener('submit', submeterResposta);
  btnPular.addEventListener('click', pularRodada);

  async function iniciarPartida() {
    console.log('🖱️ clicou em Iniciar — chamando /iniciar_partida');
    gameInfo.style.display = 'none';
    gameOver.style.display = 'none';
    btnIniciar.style.display = 'none';

    try {
      const response = await fetch('/iniciar_partida', { method: 'POST' });
      const data = await response.json();
      console.log('📨 resposta do servidor iniciar_partida:', data);

      if (data.status === 'sucesso') {
        exibirRodada(data);
      } else {
        alert(data.erro);
      }
    } catch (error) {
      console.error('Erro ao iniciar a partida:', error);
      alert('Erro ao iniciar a partida.');
    }
  }

  function exibirRodada(data) {
    gameInfo.style.display = 'block';
    rodadaAtualSpan.textContent = data.rodada;
    pontuacaoTotalSpan.textContent = data.pontuacao_total;
    palavraPrincipalH3.textContent = `Palavra principal: ${data.palavra_principal}`;

    contextoAtual = data.contexto_da_rodada;
    contextosContainer.innerHTML = '';

    if (contextoAtual.context_tip && contextoAtual.context_tip.trim() !== '') {
      const p = document.createElement('p');
      p.textContent = `${contextoAtual.context_tip}: ${contextoAtual.related_words.join(', ')}`;
      contextosContainer.appendChild(p);
    }

    tempoInicioRodada = Date.now();
    inputResposta.value = '';
  }

  async function submeterResposta(event) {
    event.preventDefault();
    const respostaJogador = inputResposta.value.trim().toLowerCase();
    const tempoDecorrido = Math.floor((Date.now() - tempoInicioRodada) / 1000);

    try {
      const response = await fetch('/submeter_resposta', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          palavra_jogador: respostaJogador,
          tempo_em_segundos: tempoDecorrido,
          contexto_enviado: contextoAtual
        })
      });
      const data = await response.json();
      console.log('📨 resposta do servidor submeter_resposta:', data);

      if (data.status === 'proxima_rodada') {
        feedbackDiv.textContent = `Rodada concluída. Pontuação desta rodada: ${data.pontuacao_rodada}.`;
        exibirRodada(data);
      } else if (data.status === 'fim') {
        gameInfo.style.display = 'none';
        gameOver.style.display = 'block';
        pontuacaoFinalSpan.textContent = data.pontuacao_final;
      } else {
        alert(data.erro);
      }
    } catch (error) {
      console.error('Erro ao submeter a resposta:', error);
      alert('Erro ao submeter a resposta.');
    }
  }

  async function pularRodada() {
    const tempoDecorrido = Math.floor((Date.now() - tempoInicioRodada) / 1000);

    try {
      const response = await fetch('/submeter_resposta', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          palavra_jogador: "",
          tempo_em_segundos: tempoDecorrido,
          contexto_enviado: contextoAtual
        })
      });
      const data = await response.json();
      console.log('📨 resposta do servidor pularRodada:', data);

      if (data.status === 'proxima_rodada') {
        feedbackDiv.textContent = `Rodada pulada. Pontuação desta rodada: 0.`;
        exibirRodada(data);
      } else if (data.status === 'fim') {
        gameInfo.style.display = 'none';
        gameOver.style.display = 'block';
        pontuacaoFinalSpan.textContent = data.pontuacao_final;
      } else {
        alert(data.erro);
      }
    } catch (error) {
      console.error('Erro ao pular a rodada:', error);
      alert('Erro ao pular a rodada.');
    }
  }
});
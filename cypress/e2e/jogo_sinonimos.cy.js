// =... CÓDIGO COM DELAYS ADICIONADOS ...==============================================
//  Garantir que o  principal funciona
// ====================================================================================
describe('Mega Teste Infinito - Inteligente e à Prova de Falsos Negativos', () => {

    it('joga partidas em loop, parando imediatamente APENAS se detectar um bug REAL', () => {
        const baseUrl = 'https://sinonimos.fun';
        const gameUrl = baseUrl + '';

        cy.intercept('POST', `${gameUrl}/iniciar_partida`).as('iniciarPartida');
        cy.intercept('POST', `${gameUrl}/submeter_resposta`).as('submeterResposta');
        cy.intercept('POST', `${gameUrl}/pular`).as('pularRodada');
        cy.intercept('POST', `${baseUrl}/api/reportar-palavra`).as('reportarPalavra');

        const normalizeText = (s) => s.toString().normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();

        const verificarEAvancarRodada = (response) => {
            cy.get('#modal-fim-rodada').should('be.visible');
            cy.log('🔎 Verificando se há palavras duplicadas no modal...');
            const seletorPalavraVerde = '.chip.user-correct-answer';
            cy.get('body').then($body => {
                const $elementosVerdes = $body.find(seletorPalavraVerde);
                if ($elementosVerdes.length > 0) {
                    const contagemPalavras = {};
                    $elementosVerdes.each((index, elemento) => {
                        const palavra = Cypress.$(elemento).text().trim();
                        contagemPalavras[palavra] = (contagemPalavras[palavra] || 0) + 1;
                    });
                    const duplicatas = Object.keys(contagemPalavras).filter(p => contagemPalavras[p] > 1);
                    if (duplicatas.length > 0) {
                        cy.log(`🐞 BUG ENCONTRADO! Palavra(s) duplicada(s): ${duplicatas.join(', ')}. REPORTANDO...`);
                        cy.get('#btn-reportar').click({force: true});
                        cy.wait(200);
                        cy.wait('@reportarPalavra');
                    } else {
                        cy.log('✅ Nenhuma duplicidade encontrada.');
                    }
                } else {
                    cy.log('⚠️ Nenhuma palavra de resposta encontrada para verificar (cenário normal ao pular).');
                }
            });
            cy.get('body').click('center');
            cy.wait(200);
            cy.get('#btn-proxima-rodada').click({force: true});
            cy.wait(500); // O delay original foi mantido, é uma boa prática.
            jogarRodada(response.body.rodada, response.body);
        };

        function jogarRodada(numeroDaRodada, dadosDaRodada) {
            if (!dadosDaRodada || !dadosDaRodada.palavra_principal || numeroDaRodada > 12) {
                cy.get('body').click('center');

                return cy.log('🏁 Condição de parada da rodada atingida.');
            }
            if (!dadosDaRodada.contexto_da_rodada) {
                cy.get('body').click('center');

                return cy.log('Fim de jogo: rodada sem contexto. Encerrando partida.');
            }

            cy.log(`\n--- JOGANDO RODADA ${numeroDaRodada} / 12 ---`);
            cy.get('body').click('center');
            cy.wait(200);

            cy.get('#palavra-principal').should('contain', dadosDaRodada.palavra_principal);
            cy.get('body').click('center');
            cy.wait(200);

            const contextoId = dadosDaRodada.contexto_da_rodada.context_id;
            const rolagemDoDado = Cypress._.random(1, 25);
            cy.log(`🎲 Rolagem do dado: ${rolagemDoDado}`);

            if (rolagemDoDado === 1 || rolagemDoDado === 9) {
                cy.log('Ação: PULAR a rodada.');
                cy.get('#btn-pular').click({force: true});
                cy.wait(300);
                cy.get('body').click('center');
                cy.wait(200);

                cy.wait('@pularRodada').then(({response}) => verificarEAvancarRodada(response));
                cy.get('body').click('center');

                return;
            }

            if (rolagemDoDado === 1) {
                cy.log('Ação: REPORTAR a rodada.');
                cy.get('#btn-pular').click({force: true});
                cy.wait(300);
                cy.wait('@pularRodada').then(({response}) => {
                    cy.get('#modal-fim-rodada').should('be.visible');
                    cy.get('#btn-reportar').click();
                    cy.wait('@reportarPalavra');
                    cy.wait(200);
                    cy.get('body').click('center');
                    cy.wait(200);

                    verificarEAvancarRodada(response);
                    cy.get('body').click('center');
                });
                cy.get('body').click('center');

                return;
            }

            cy.log('Ação: TENTAR RESPONDER.');
            cy.request('GET', `${gameUrl}/contexto/${contextoId}`).then((response) => {
                    const respostasCorretas = response.body.related_words || [];
                    const respostasAleatorias = Array.from({length: 10}, () => (Math.random().toString(36).substring(2, 8)));
                    let todasAsOpcoes = Cypress._.shuffle([...respostasCorretas, ...respostasAleatorias]);

                    function tentarResponder(tentativasRestantes) {
                        if (tentativasRestantes === 0) {
                            cy.get('body').click('center');
                            cy.wait(200);

                            cy.get('#btn-pular').click({force: true});
                            cy.wait(300);
                            cy.get('body').click('center');
                            cy.wait(200);

                            cy.wait('@pularRodada').then(({response}) => verificarEAvancarRodada(response));
                            cy.get('body').click('center');

                            return;
                        }
                        const palavraSorteada = todasAsOpcoes.pop() || 'erro';


                        const respostasCorretasNormalizadas = respostasCorretas.map(normalizeText);
                        const eraPraSerCorreta = respostasCorretasNormalizadas.includes(normalizeText(palavraSorteada));

                        cy.get('#input-resposta').clear({force: true}).type(palavraSorteada, {force: true});
                        cy.wait(250);
                        cy.get('#form-resposta').submit({force: true});
                        cy.get('body').click('center');

                        cy.wait('@submeterResposta').then((intercept) => {
                                const status = intercept.response.body.status;
                                if (status === 'proxima_rodada') {
                                    return verificarEAvancarRodada(intercept.response);
                                } else if (status === 'fim') {
                                    cy.log('Último modal detectado. Tratando antes de finalizar...');

                                    cy.get('#modal-fim-rodada').should('be.visible');
                                    cy.get('body').click('center');
                                    cy.wait(200);
                                    cy.get('#btn-proxima-rodada').click({force: true});
                                    cy.wait(300);
                                    cy.get('body').click('center');

                                    cy.log('🏁 PARTIDA FINALIZADA! Reiniciando em 3 segundos...');
                                    cy.get('#game-over-screen', {timeout: 10000}).should('be.visible');
                                    cy.get('#btn-reiniciar').click();
                                    cy.wait(300);
                                    cy.get('body').click('center');
                                    cy.get('#initial-screen').should('be.visible');
                                    cy.wait(3000).then(() => {
                                        jogarPartidaCompleta();
                                    });
                                } else { // mesma_rodada
                                    cy.get('body').click('center');
                                    cy.wait(200);

                                    cy.log(`❌ Backend informou que "${palavraSorteada}" está incorreta. Verificando se isso é um bug...`);

                                    if (eraPraSerCorreta) {
                                        const errorMessage = `🐞 BUG CRÍTICO REAL: A palavra "${palavraSorteada}" é uma resposta VÁLIDA, mas o backend a rejeitou. Respostas corretas: [${respostasCorretas.join(', ')}]`;
                                        throw new Error(errorMessage);
                                    }

                                    cy.log('✅ A palavra era aleatória/inválida e o backend a rejeitou corretamente. O teste continua.');
                                    cy.get('#tentativas-restantes').should('contain', tentativasRestantes - 1);
                                    cy.get('body').click('center');
                                    cy.wait(200);
                                    return tentarResponder(tentativasRestantes - 1);

                                }
                            }
                        )
                        ;
                    }

                    cy.get('body').click('center');

                    return tentarResponder(5);
                }
            )
            ;
        }

        function jogarPartidaCompleta() {
            cy.log('🚀 INICIANDO NOVA PARTIDA NO LOOP...');
            cy.visit(gameUrl);
            cy.get('#btn-iniciar').click();
            cy.wait(300);
            cy.get('body').click('center');
            cy.wait(200);
            cy.wait('@iniciarPartida').then(({response}) => {
                jogarRodada(1, response.body);
            });
        }


        cy.get('body').click('center');
        cy.wait(200);

        jogarPartidaCompleta();
    });
})
;
// ====================================================================================
// describe('Teste de Fluxo Específico - Pular e Reportar Todas as Rodadas', () => {
//
//     it('deve pular, reportar e fechar o modal clicando fora para avançar as rodadas', () => {
//         const baseUrl = 'https://sinonimos.fun';
//         const gameUrl = baseUrl + '';
//
//         cy.intercept('POST', `${gameUrl}/iniciar_partida`).as('iniciarPartida');
//         cy.intercept('POST', `${gameUrl}/pular`).as('pularRodada');
//         cy.intercept('POST', `${baseUrl}/api/reportar-palavra`).as('reportarPalavra');
//
//         function pularEReportarRodada(numeroDaRodada) {
//             if (numeroDaRodada > 13) { // CONDIÇÃO DE PARADA CORRIGIDA
//                 cy.log('--- Fluxo de Pular/Reportar finalizado! ---');
//                 return;
//             }
//
//             cy.log(`\n--- EXECUTANDO AÇÕES PARA A RODADA ${numeroDaRodada} / 12 ---`);
//
//             cy.get('#rodada-atual', {timeout: 10000}).should('contain.text', numeroDaRodada);
//             cy.get('#btn-pular').click({force: true});
//
//
//             cy.wait('@pularRodada').then(() => {
//                 cy.get('#modal-fim-rodada').should('be.visible');
//                 cy.get('#btn-reportar').click()
//                 cy.get('body').click('center');
//
//                 cy.wait('@reportarPalavra').then(() => {
//
//                     cy.log('Fechando o modal com o clique no body, como descoberto...');
//                     cy.get('body').click('center');
//                     cy.get('body').click('center');
//
//
//                     // Agora a recursão é chamada com segurança.
//                     pularEReportarRodada(numeroDaRodada + 1);
//                 });
//             });
//         }
//
//         // --- Início do Teste ---
//         cy.visit(gameUrl);
//         cy.get('#btn-iniciar').click();
//
//         cy.wait('@iniciarPartida').then(() => {
//             pularEReportarRodada(1);
//         });
//
//         cy.get('#game-over-screen', {timeout: 20000}).should('be.visible');
//         cy.get('#btn-reiniciar').should('be.visible');
//         cy.log('O jogo foi finalizado corretamente e a tela de Game Over foi exibida.');
//     });
// });
//
//
// // //  Tentar quebrar a aplicação para encontrar bugs.
// describe('bad way - Testes de Bugs e Erros', () => {
//
//     it('deve exibir uma mensagem de erro se a API falhar ao iniciar o jogo', () => {
//         cy.intercept('POST', '/iniciar_partida', {
//             statusCode: 500,
//             body: {detail: 'Erro forçado pelo teste.'}
//         }).as('falhaAoIniciar');
//         cy.visit('https://sinonimos.fun');
//         cy.get('#btn-iniciar').click();
//         cy.wait('@falhaAoIniciar');
//         cy.contains('Erro ao iniciar').should('be.visible');
//         cy.get('#game-screen').should('not.be.visible');
//     });
//
//     it('deve mostrar a mensagem de "resposta incorreta" e diminuir as tentativas', () => {
//         cy.intercept('POST', '/iniciar_partida', {
//             body: {rodada: 1, palavra_principal: 'Feliz', tentativas_restantes: 5},
//         }).as('iniciarPartida');
//         cy.intercept('POST', '/submeter_resposta', {
//             body: {status: 'mesma_rodada', tentativas_restantes: 4},
//         }).as('respostaErrada');
//
//         cy.visit('https://sinonimos.fun');
//         cy.get('#btn-iniciar').click();
//         cy.wait('@iniciarPartida');
//
//         cy.get('#tentativas-restantes').should('contain', '5');
//         cy.get('#input-resposta').type('triste');
//         cy.get('#form-resposta').submit();
//         cy.wait('@respostaErrada');
//
//         cy.contains('Resposta incorreta').should('be.visible');
//         cy.get('#tentativas-restantes').should('contain', '4');
//     });
//
// });
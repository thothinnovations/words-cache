// ====================================================================================
//  Garantir que o  principal funciona
// ====================================================================================
describe('Teste Dinâmico Final - Partida Completa e Imprevisível', () => {

    it('deve jogar as 12 rodadas de forma dinâmica e finalizar', () => {
        const baseUrl = 'https://jvruzza.ngrok.dev';
        const gameUrl = baseUrl + '/syn';

        cy.intercept('POST', `${gameUrl}/iniciar_partida`).as('iniciarPartida');
        cy.intercept('POST', `${gameUrl}/submeter_resposta`).as('submeterResposta');
        cy.intercept('POST', `${gameUrl}/pular`).as('pularRodada');
        cy.intercept('POST', `${baseUrl}/api/reportar-palavra`).as('reportarPalada');

        const avancarRodada = (response) => {
            cy.get('#modal-fim-rodada').should('be.visible');
            cy.get('#btn-proxima-rodada').click({force: true});
            cy.wait(500);
            jogarRodada(response.body.rodada, response.body);
        };

        function jogarRodada(numeroDaRodada, dadosDaRodada) {
            if (!dadosDaRodada || !dadosDaRodada.palavra_principal || numeroDaRodada > 13) {
                return cy.log('--- Jogo finalizado! ---');
            }

            cy.log(`\n--- JOGANDO RODADA DINÂMICA ${numeroDaRodada} / 12 ---`);
            cy.get('#rodada-atual').then((value) => {
                var numero = value.text()
                var isModal = parseInt(numero) !== parseInt(numeroDaRodada);
                if (isModal) {
                    cy.get('body').click('center');
                    cy.get('body').click('center');
                }
            });
            cy.get('#palavra-principal').should('contain', dadosDaRodada.palavra_principal);

            const contextoId = dadosDaRodada.contexto_da_rodada.synonyms_context_id;
            const rolagemDoDado = Cypress._.random(1, 20);
            cy.log(`Rolagem do D20: ${rolagemDoDado}`);

            if (rolagemDoDado === 1) { // Pular
                cy.log('D20 = 1: O jogador vai PULAR a rodada.');
                cy.get('#btn-pular').click({force: true});
                // ✨ CORREÇÃO: Extrai 'response' do objeto de interceptação
                cy.wait('@pularRodada').then(({response}) => avancarRodada(response));
                return;
            }

            if (rolagemDoDado === 20) { // Reportar
                cy.log('D20 = 20: O jogador vai REPORTAR a rodada.');
                cy.get('#btn-pular').click({force: true});
                cy.wait('@pularRodada').then(({response}) => {
                    cy.get('#modal-fim-rodada').should('be.visible');
                    cy.get('#btn-reportar').click();
                    cy.wait('@reportarPalada');
                    avancarRodada(response);
                });
                return;
            }

            cy.request('GET', `${gameUrl}/contexto/${contextoId}`).then((response) => {
                const respostasCorretas = response.body.related_words || [];
                console.log(`Respostas Corretas para a Rodada ${numeroDaRodada}:`, respostasCorretas);

                const respostasAleatorias = Array.from({length: Math.max(1, respostasCorretas.length)}, () => (Math.random().toString(36).substring(2, 8)));
                let todasAsOpcoes = Cypress._.shuffle([...respostasCorretas, ...respostasAleatorias]);


                function tentarResponder(tentativasRestantes) {
                    if (tentativasRestantes === 0) {
                        cy.get('#btn-pular').click({force: true});
                        cy.wait('@pularRodada').then(({response}) => avancarRodada(response));
                        return;
                    }

                    const palavraSorteada = todasAsOpcoes.pop() || 'erro';
                    cy.get('#input-resposta').clear({force: true}).type(palavraSorteada, {force: true});
                    cy.get('#form-resposta').submit({force: true});
                    return cy.wait('@submeterResposta').then((intercept) => {
                        const status = intercept.response.body.status;

                        if (status === 'proxima_rodada') {
                            cy.log(`ACERTOU/ERROU TUDO. Avançando para próxima rodada...`);
                            return avancarRodada(intercept.response);
                        } else if (status === 'fim') {
                            cy.log(`FIM DO JOGO! Fechando o último modal...`);
                            cy.get('#modal-fim-rodada').should('be.visible');
                             cy.get('body').click('center');
                            cy.get('#btn-proxima-rodada').click({force: true});
                            cy.get('body').click('center');

                            cy.get('#game-over-screen', {timeout: 10000}).should('be.visible');
                            cy.get('#btn-reiniciar').click();
                            cy.get('#initial-screen').should('be.visible');
                        } else { // status === 'mesma_rodada'
                            cy.log(`ERROU. Tentando de novo...`);
                            cy.get('#tentativas-restantes').should('contain', tentativasRestantes - 1);
                            return tentarResponder(tentativasRestantes - 1);
                        }
                    });
                }

                return tentarResponder(5);
            });
        }

        // --- Início do Teste ---
        cy.visit(gameUrl);
        cy.get('#btn-iniciar').click();

        cy.wait('@iniciarPartida').then(({response}) => {

            return jogarRodada(1, response.body);
        })


    });
});


// //  Tentar quebrar a aplicação para encontrar bugs.
// describe('bad way - Testes de Bugs e Erros', () => {
//
//     it('deve exibir uma mensagem de erro se a API falhar ao iniciar o jogo', () => {
//         cy.intercept('POST', '/syn/iniciar_partida', {
//             statusCode: 500,
//             body: {detail: 'Erro forçado pelo teste.'}
//         }).as('falhaAoIniciar');
//         cy.visit('jvruzza.ngrok.dev');
//         cy.get('#btn-iniciar').click();
//         cy.wait('@falhaAoIniciar');
//         cy.contains('Erro ao iniciar').should('be.visible');
//         cy.get('#game-screen').should('not.be.visible');
//     });
//
//     it('deve mostrar a mensagem de "resposta incorreta" e diminuir as tentativas', () => {
//         cy.intercept('POST', '/syn/iniciar_partida', {
//             body: {rodada: 1, palavra_principal: 'Feliz', tentativas_restantes: 5},
//         }).as('iniciarPartida');
//         cy.intercept('POST', '/syn/submeter_resposta', {
//             body: {status: 'mesma_rodada', tentativas_restantes: 4},
//         }).as('respostaErrada');
//
//         cy.visit('jvruzza.ngrok.dev');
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
// cypress/e2e/home_page.cy.js

describe('Teste da Página Inicial', () => {
  it('Verifica o título da página e navega para outra página', () => {
    // 1. Visita a URL do seu site
    cy.visit('http://localhost:3000'); // Ou a URL do seu site em produção

    // 2. Verifica se o título da página está correto
    cy.title().should('include', 'Jogo de Sinônimos');

    // 3. Encontra um elemento e clica nele
    // Supondo que você tenha um link com o texto "Sobre"
    cy.contains('Iniciar Partida').click();



    // 5. Verifica se um elemento existe na nova página
    cy.get('h1').should('contain', 'Sobre Nossa Empresa');
  });
});
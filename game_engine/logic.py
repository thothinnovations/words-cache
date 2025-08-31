from game_engine.configuration import (
    TOLERANCIA_SEGUNDOS,
    TEMPO_MAX_PONTOS,
    PONTOS_MAX_PALAVRA,
    PONTOS_MIN_PALAVRA
)


def calcular_pontos_tempo(tempo_em_segundos: int) -> int:
    atraso = max(0, int(tempo_em_segundos) - TOLERANCIA_SEGUNDOS)
    return max(0, TEMPO_MAX_PONTOS - atraso)


def calcular_pontos_palavra_pa(posicao_sinonimo: int, total_de_respostas: int) -> int:
    if posicao_sinonimo < 0:
        return 0
    if total_de_respostas <= 1:
        return PONTOS_MAX_PALAVRA
    penalidade_dinamica = (PONTOS_MAX_PALAVRA - PONTOS_MIN_PALAVRA) / (total_de_respostas - 1)
    pontos = PONTOS_MAX_PALAVRA - (posicao_sinonimo * penalidade_dinamica)
    return round(max(PONTOS_MIN_PALAVRA, int(pontos)))


def bonus_tentativa(tentativas_usadas: int) -> int:
    bonuses = [500, 375, 250, 125, 0]
    idx = tentativas_usadas - 1
    return bonuses[idx] if 0 <= idx < len(bonuses) else 0

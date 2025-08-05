import random
import time

def carregar_palavras():
    with open('lexico.txt', 'r', encoding='utf-8') as f:
        return [linha.strip() for linha in f if linha.strip()]

t = time.time()
palavras = carregar_palavras()

print(f"{len(palavras)} palavras carregadas")

i = 0
maximo = len(palavras)-1

while i < 1_000_000:
    sorteada = palavras[
        random.randint(0, maximo)
    ]
    print(sorteada)
    i += 1

print(f"{time.time() - t} segundos")

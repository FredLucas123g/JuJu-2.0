"""
Modo de funcionamento da Juju.

JUJU_MODO=publico  -> site aberto pra qualquer visitante (cada um com a sua
                      conversa separada, só na memória do servidor, com
                      limites de uso e ferramentas arriscadas desligadas).
(sem nada)         -> uso pessoal, como sempre foi.
"""
import os

PUBLICO = os.environ.get("JUJU_MODO", "").strip().lower() in ("publico", "público", "public")


def ligado(nome_variavel):
    """True se a variável de ambiente está como 1/sim/true/on."""
    return os.environ.get(nome_variavel, "").strip().lower() in ("1", "sim", "true", "on")


def numero(nome_variavel, padrao):
    try:
        return int(os.environ.get(nome_variavel, padrao))
    except ValueError:
        return padrao

"""Quem é o visitante da requisição atual (usado só no modo público)."""
import contextvars

_atual = contextvars.ContextVar("visitante_atual", default=None)


def definir(visitante_id):
    return _atual.set(visitante_id)


def atual():
    return _atual.get()


def limpar():
    _atual.set(None)

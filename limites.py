"""
Limites de uso do site público — protegem a sua chave da Groq (que é
compartilhada por TODOS os visitantes) contra abuso e contra estourar a cota.

Tudo fica na memória do servidor (precisa rodar com 1 processo só).
Ajustáveis por variáveis de ambiente (valores padrão entre parênteses):
  JUJU_LIMITE_RAJADA_MIN     mensagens por minuto, por visitante (6)
  JUJU_LIMITE_VISITANTE_HORA mensagens por hora, por visitante (30)
  JUJU_LIMITE_IP_HORA        mensagens por hora, por IP (60)
  JUJU_LIMITE_GLOBAL_DIA     mensagens por dia, no site todo (1500)
"""
import threading
import time
from collections import deque
from datetime import date

import modo

_trava = threading.Lock()
_janelas = {}            # chave -> deque de horários
_global = {"dia": None, "total": 0}


def _limpar_antigas(agora):
    if len(_janelas) < 5000:
        return
    for chave in [k for k, d in _janelas.items() if not d or agora - d[-1] > 3700]:
        _janelas.pop(chave, None)


def _checar(chave, limite, janela_s, agora):
    """Registra e devolve (ok, segundos_ate_liberar)."""
    fila = _janelas.setdefault(chave, deque())
    while fila and agora - fila[0] > janela_s:
        fila.popleft()
    if len(fila) >= limite:
        return False, int(janela_s - (agora - fila[0])) + 1
    return True, 0


def permitir(visitante_id, ip):
    """Devolve (True, "") se pode responder, ou (False, mensagem amigável)."""
    agora = time.time()
    lim_rajada = modo.numero("JUJU_LIMITE_RAJADA_MIN", 6)
    lim_visitante = modo.numero("JUJU_LIMITE_VISITANTE_HORA", 30)
    lim_ip = modo.numero("JUJU_LIMITE_IP_HORA", 60)
    lim_dia = modo.numero("JUJU_LIMITE_GLOBAL_DIA", 1500)

    with _trava:
        _limpar_antigas(agora)
        hoje = date.today().isoformat()
        if _global["dia"] != hoje:
            _global["dia"], _global["total"] = hoje, 0
        if _global["total"] >= lim_dia:
            return False, ("Hoje a Juju já conversou muito e precisa descansar. "
                           "Volte amanhã! 💜")

        for chave, lim, janela, texto in (
            (f"r:{visitante_id}", lim_rajada, 60, "Calma, tô acompanhando! Dá um minutinho e manda de novo."),
            (f"v:{visitante_id}", lim_visitante, 3600, "Você usou o limite de mensagens por hora."),
            (f"i:{ip}", lim_ip, 3600, "Muitas mensagens vindas da sua rede agora."),
        ):
            ok, espera = _checar(chave, lim, janela, agora)
            if not ok:
                minutos = max(1, espera // 60)
                if espera < 60:
                    quando = f"em {espera}s"
                else:
                    quando = f"em cerca de {minutos} min"
                return False, f"{texto} Tente de novo {quando}."

        for chave in (f"r:{visitante_id}", f"v:{visitante_id}", f"i:{ip}"):
            _janelas[chave].append(agora)
        _global["total"] += 1
    return True, ""


def zerar():
    """Só pra testes."""
    with _trava:
        _janelas.clear()
        _global.update(dia=None, total=0)

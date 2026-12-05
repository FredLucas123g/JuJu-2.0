"""
Camada opcional de armazenamento em nuvem (MongoDB Atlas).

Só entra em ação quando a variável de ambiente MONGODB_URI estiver
definida — é o que acontece quando a Juju está hospedada (Render, por
exemplo), pra memória e estado sobreviverem a reinícios/"soninhos" do
servidor, já que lá o disco local é temporário.

Rodando no seu PC (terminal, gráfica) sem essa variável definida, esse
módulo fica inativo e memoria.py / estado.py continuam funcionando
exatamente como sempre funcionaram: arquivos JSON na mesma pasta.
"""

import copy
import os
import threading
import time

import modo
import visitante

# No MODO PÚBLICO nada vai pro disco nem pro MongoDB: a conversa de cada
# visitante fica só na memória do servidor, separada das dos outros, e some
# depois de um tempo sem uso (JUJU_TTL_HORAS, padrão 3) ou quando o servidor
# reinicia. É de propósito: privacidade e nenhum dado pessoal guardado.
TTL_SEGUNDOS = modo.numero("JUJU_TTL_HORAS", 3) * 3600
MAX_VISITANTES = modo.numero("JUJU_MAX_VISITANTES", 400)
_ram = {}   # visitante_id -> {"t": último uso, "docs": {(colecao, doc_id): dict}}
_trava_ram = threading.Lock()

MONGODB_URI = os.environ.get("MONGODB_URI")

_cliente = None
_banco = None


def usando_nuvem():
    """True quando há MongoDB configurado OU no modo público (que usa o
    armazenamento em memória por visitante, logo abaixo). Quem chama não
    precisa saber a diferença."""
    return modo.PUBLICO or bool(MONGODB_URI)


def _podar_ram(agora):
    for vid in [v for v, d in _ram.items() if agora - d["t"] > TTL_SEGUNDOS]:
        _ram.pop(vid, None)
    while len(_ram) > MAX_VISITANTES:  # passou do limite: sai o mais antigo
        mais_antigo = min(_ram, key=lambda v: _ram[v]["t"])
        _ram.pop(mais_antigo, None)


def visitantes_ativos():
    with _trava_ram:
        return len(_ram)


def _obter_banco():
    global _cliente, _banco
    if _banco is not None:
        return _banco
    from pymongo import MongoClient
    _cliente = MongoClient(MONGODB_URI)
    _banco = _cliente["juju"]
    return _banco


def _ler_ram(colecao, doc_id):
    vid = visitante.atual()
    if not vid:
        return None
    with _trava_ram:
        reg = _ram.get(vid)
        if not reg:
            return None
        reg["t"] = time.time()
        doc = reg["docs"].get((colecao, doc_id))
        return copy.deepcopy(doc) if doc is not None else None


def _salvar_ram(colecao, doc_id, dados):
    vid = visitante.atual()
    if not vid:
        return False
    agora = time.time()
    with _trava_ram:
        _podar_ram(agora)
        reg = _ram.setdefault(vid, {"t": agora, "docs": {}})
        reg["t"] = agora
        reg["docs"][(colecao, doc_id)] = copy.deepcopy(dict(dados))
        _podar_ram(agora)
    return True


def _apagar_ram(colecao, doc_id):
    vid = visitante.atual()
    if not vid:
        return
    with _trava_ram:
        reg = _ram.get(vid)
        if reg:
            reg["docs"].pop((colecao, doc_id), None)


def ler_documento(colecao, doc_id):
    """Retorna o dict salvo (sem o campo _id), ou None se não existir ou
    se der qualquer erro de conexão — nesse caso quem chamou decide o
    que fazer (normalmente cai num valor padrão, igual já acontecia com
    arquivo local ausente)."""
    if modo.PUBLICO:
        return _ler_ram(colecao, doc_id)
    try:
        banco = _obter_banco()
        doc = banco[colecao].find_one({"_id": doc_id})
        if doc:
            doc.pop("_id", None)
            return doc
    except Exception:
        pass
    return None


def salvar_documento(colecao, doc_id, dados):
    """Salva (substituindo) o documento inteiro. Retorna True se deu
    certo, False se não (a conversa segue normalmente mesmo assim, igual
    já acontecia quando salvar em arquivo local falhava)."""
    if modo.PUBLICO:
        return _salvar_ram(colecao, doc_id, dados)
    try:
        banco = _obter_banco()
        documento = dict(dados)
        documento["_id"] = doc_id
        banco[colecao].replace_one({"_id": doc_id}, documento, upsert=True)
        return True
    except Exception:
        return False


def apagar_documento(colecao, doc_id):
    if modo.PUBLICO:
        return _apagar_ram(colecao, doc_id)
    try:
        banco = _obter_banco()
        banco[colecao].delete_one({"_id": doc_id})
    except Exception:
        pass

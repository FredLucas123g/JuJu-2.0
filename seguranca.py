"""
Módulo de segurança da Juju: tela de bloqueio com senha, usada tanto pela
versão desktop (juju_gui.py) quanto pela versão web (app.py).

A senha em si NUNCA é guardada em texto puro — só um hash (com salt
aleatório) fica salvo em `senha_juju.json`, ao lado dos outros arquivos
de estado da Juju.

Na primeira vez que a Juju é aberta (nenhuma senha configurada ainda),
a tela de bloqueio pede pra você CRIAR uma senha. Nas próximas vezes, ela
pede pra digitar a senha já criada.
"""

import hashlib
import json
import os
import secrets

PASTA_SCRIPT = os.path.dirname(os.path.abspath(__file__))
ARQUIVO_SENHA = os.path.join(PASTA_SCRIPT, "senha_juju.json")


def senha_configurada():
    """True se já existe uma senha salva em disco."""
    return os.path.exists(ARQUIVO_SENHA)


def _hash_senha(senha, salt):
    # PBKDF2-HMAC-SHA256 com bastante iteração — bem mais resistente a
    # força bruta do que um sha256 direto, mesmo pra uma senha local.
    return hashlib.pbkdf2_hmac(
        "sha256", senha.encode("utf-8"), salt.encode("utf-8"), 200_000
    ).hex()


def definir_senha(senha):
    """Cria (ou troca) a senha, salvando só o hash — nunca o texto puro."""
    salt = secrets.token_hex(16)
    dados = {"salt": salt, "hash": _hash_senha(senha, salt)}
    try:
        with open(ARQUIVO_SENHA, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def verificar_senha(senha):
    """Confere se a senha digitada bate com a que está salva. Se ainda não
    houver senha configurada, sempre retorna False (força criar uma
    primeiro, em vez de deixar passar sem senha nenhuma)."""
    if not senha_configurada():
        return False
    try:
        with open(ARQUIVO_SENHA, "r", encoding="utf-8") as f:
            dados = json.load(f)
        salt = dados.get("salt", "")
        return secrets.compare_digest(_hash_senha(senha, salt), dados.get("hash", ""))
    except (json.JSONDecodeError, OSError, KeyError):
        return False


def apagar_senha():
    """Remove a senha salva (útil se um dia você quiser 'esquecer' a senha
    atual e configurar uma nova do zero)."""
    try:
        if os.path.exists(ARQUIVO_SENHA):
            os.remove(ARQUIVO_SENHA)
    except OSError:
        pass

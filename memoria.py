"""
Módulo de memória permanente da Juju.

Salva o histórico de conversas em um arquivo JSON local, para que a Juju
"lembre" de conversas anteriores mesmo depois de fechar e abrir o programa
de novo.

Usado tanto pela versão terminal (juju.py) quanto pela gráfica (juju_gui.py).
"""

import json
import os

import armazenamento_nuvem as nuvem

PASTA_SCRIPT = os.path.dirname(os.path.abspath(__file__))
ARQUIVO_MEMORIA = os.path.join(PASTA_SCRIPT, "memoria_juju.json")

COLECAO_MEMORIA = "memoria"
DOC_ID_HISTORICO = "historico"

MAX_MENSAGENS_SALVAS = 500     # limite de mensagens guardadas no arquivo
MAX_MENSAGENS_CONTEXTO = 14    # quantas mensagens recentes são enviadas à IA
                                # (evita gastar tokens demais com conversas antigas)


def carregar_historico():
    """Lê o histórico salvo (nuvem se estiver hospedada, senão arquivo
    local em disco). Retorna lista vazia se não existir nada ainda."""
    if nuvem.usando_nuvem():
        doc = nuvem.ler_documento(COLECAO_MEMORIA, DOC_ID_HISTORICO)
        if doc and isinstance(doc.get("mensagens"), list):
            return doc["mensagens"]
        return []

    if not os.path.exists(ARQUIVO_MEMORIA):
        return []
    try:
        with open(ARQUIVO_MEMORIA, "r", encoding="utf-8") as f:
            dados = json.load(f)
            if isinstance(dados, list):
                return dados
    except (json.JSONDecodeError, OSError):
        pass
    return []


def salvar_historico(historico):
    """Salva o histórico completo (sem a mensagem de sistema) na nuvem se
    estiver hospedada, senão em disco local."""
    historico_para_salvar = historico[-MAX_MENSAGENS_SALVAS:]

    if nuvem.usando_nuvem():
        nuvem.salvar_documento(COLECAO_MEMORIA, DOC_ID_HISTORICO, {"mensagens": historico_para_salvar})
        return

    try:
        with open(ARQUIVO_MEMORIA, "w", encoding="utf-8") as f:
            json.dump(historico_para_salvar, f, ensure_ascii=False, indent=2)
    except OSError:
        pass  # se não conseguir salvar, a conversa continua funcionando normalmente


def apagar_memoria():
    """Remove a memória permanente (nuvem ou arquivo local, conforme o
    ambiente)."""
    if nuvem.usando_nuvem():
        nuvem.apagar_documento(COLECAO_MEMORIA, DOC_ID_HISTORICO)
        return

    try:
        if os.path.exists(ARQUIVO_MEMORIA):
            os.remove(ARQUIVO_MEMORIA)
    except OSError:
        pass


# ============================================================
# DATA E HORA EM TEMPO REAL
# ============================================================

DIAS_DA_SEMANA = [
    "segunda-feira", "terça-feira", "quarta-feira",
    "quinta-feira", "sexta-feira", "sábado", "domingo",
]

MESES = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]


def contexto_temporal():
    """Gera uma frase com a data e hora atuais, em português, pra IA sempre
    saber 'quando' ela está — evita buscas erradas por causa de datas."""
    from datetime import datetime
    agora = datetime.now()
    dia_semana = DIAS_DA_SEMANA[agora.weekday()]
    mes = MESES[agora.month - 1]
    return (
        f"Informação de contexto (sempre atual, use para interpretar 'hoje', "
        f"'agora', 'esse ano', notícias recentes, e para montar buscas corretas): "
        f"hoje é {dia_semana}, {agora.day} de {mes} de {agora.year}, "
        f"agora são {agora.strftime('%H:%M')} (horário local do usuário)."
    )

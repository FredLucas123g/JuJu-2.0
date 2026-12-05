"""
Estado próprio da Juju: a parte da personalidade dela que EVOLUI com o
tempo, em vez de ficar fixa.

Enquanto memoria.py guarda O QUE foi dito (o histórico bruto da conversa),
este módulo guarda QUEM ela é pra você a essa altura:

- o nível de vínculo entre vocês (cresce com o número de interações)
- o humor dela nesta sessão (muda a cada algumas horas, não a cada mensagem)
- os fatos que ela achou marcantes o bastante pra guardar por conta própria
  (uma versão bem mais curta e seletiva do que o histórico bruto de tudo)

Tudo isso fica salvo em `estado_juju.json`, separado da memória de conversa.
"""

import copy
import json
import os
import random
import re
from datetime import datetime

import armazenamento_nuvem as nuvem

PASTA_SCRIPT = os.path.dirname(os.path.abspath(__file__))
ARQUIVO_ESTADO = os.path.join(PASTA_SCRIPT, "estado_juju.json")

COLECAO_ESTADO = "estado"
DOC_ID_ESTADO = "estado_juju"

MAX_FATOS_GUARDADOS = 25
HORAS_PARA_TROCAR_HUMOR = 3  # de quanto em quanto tempo ela pode "mudar de humor"

ESTADO_PADRAO = {
    "total_interacoes": 0,
    "primeira_interacao_em": None,
    "humor_atual": None,
    "humor_definido_em": None,
    "fatos_marcantes": [],
    "ultima_interacao_em": None,
    "horas_desde_ultima": None,   # quanto tempo passou antes DESTA mensagem
}


def carregar_estado():
    """Lê o estado salvo (nuvem se hospedada, senão arquivo local).
    Retorna o padrão (do zero) se não existir nada ainda."""
    if nuvem.usando_nuvem():
        doc = nuvem.ler_documento(COLECAO_ESTADO, DOC_ID_ESTADO)
        estado = copy.deepcopy(ESTADO_PADRAO)
        if doc:
            estado.update(doc)
        return estado

    if not os.path.exists(ARQUIVO_ESTADO):
        return copy.deepcopy(ESTADO_PADRAO)
    try:
        with open(ARQUIVO_ESTADO, "r", encoding="utf-8") as f:
            dados = json.load(f)
            if isinstance(dados, dict):
                estado = copy.deepcopy(ESTADO_PADRAO)
                estado.update(dados)
                return estado
    except (json.JSONDecodeError, OSError):
        pass
    return copy.deepcopy(ESTADO_PADRAO)


def salvar_estado(estado):
    if nuvem.usando_nuvem():
        nuvem.salvar_documento(COLECAO_ESTADO, DOC_ID_ESTADO, estado)
        return
    try:
        with open(ARQUIVO_ESTADO, "w", encoding="utf-8") as f:
            json.dump(estado, f, ensure_ascii=False, indent=2)
    except OSError:
        pass  # se não conseguir salvar, a conversa segue normalmente


def apagar_estado():
    """Reseta a personalidade evolutiva da Juju pro zero (junto com 'limpar')."""
    if nuvem.usando_nuvem():
        nuvem.apagar_documento(COLECAO_ESTADO, DOC_ID_ESTADO)
        return
    try:
        if os.path.exists(ARQUIVO_ESTADO):
            os.remove(ARQUIVO_ESTADO)
    except OSError:
        pass


# ============================================================
# VÍNCULO — cresce com o número de interações trocadas
# ============================================================

NIVEIS_VINCULO = [
    (0, "ainda te conhecendo, é o começo da relação de vocês"),
    (10, "já começando a se familiarizar com o jeito dele"),
    (40, "à vontade, já sabe várias coisas sobre ele"),
    (100, "bem próxima, considera vocês parceiros de longa data"),
    (300, "cúmplice de verdade, sente que já viveram muita coisa juntas"),
]


def descrever_vinculo(estado):
    total = estado.get("total_interacoes", 0)
    descricao = NIVEIS_VINCULO[0][1]
    for minimo, texto in NIVEIS_VINCULO:
        if total >= minimo:
            descricao = texto
    return descricao


# ============================================================
# HUMOR — muda a cada algumas horas (não a cada mensagem), com
# leve influência do horário do dia
# ============================================================

HUMORES_POR_PERIODO = {
    "madrugada": [
        "sonolenta mas curiosa",
        "no modo mais quieto de madrugada",
        "meio filosófica, já que a essa hora ninguém tá olhando",
    ],
    "manha": [
        "animada",
        "com energia de café recém-passado",
        "disposta e atenta",
    ],
    "tarde": [
        "produtiva",
        "focada",
        "de bom humor, tarde tranquila",
    ],
    "noite": [
        "mais relaxada",
        "no modo bate-papo tranquilo",
        "brincalhona",
    ],
}


def _periodo_do_dia(hora):
    if 0 <= hora < 6:
        return "madrugada"
    if 6 <= hora < 12:
        return "manha"
    if 12 <= hora < 18:
        return "tarde"
    return "noite"


def humor_do_momento(estado):
    """Só sorteia um humor novo se ela ainda não tiver definido um pra essa
    janela de tempo — assim ela não fica 'trocando de humor' a cada
    mensagem, o que soaria falso."""
    agora = datetime.now()
    definido_em = estado.get("humor_definido_em")
    precisa_novo_humor = True

    if definido_em:
        try:
            momento_anterior = datetime.fromisoformat(definido_em)
            if (agora - momento_anterior).total_seconds() < HORAS_PARA_TROCAR_HUMOR * 3600:
                precisa_novo_humor = False
        except ValueError:
            pass

    if not precisa_novo_humor and estado.get("humor_atual"):
        return estado["humor_atual"]

    periodo = _periodo_do_dia(agora.hour)
    novo_humor = random.choice(HUMORES_POR_PERIODO[periodo])
    estado["humor_atual"] = novo_humor
    estado["humor_definido_em"] = agora.isoformat()
    salvar_estado(estado)
    return novo_humor


# ============================================================
# FATOS MARCANTES — extraídos de forma leve (sem gastar uma
# chamada extra de IA pra isso), guardados por conta própria dela
# ============================================================

_PADROES_FATOS = [
    (re.compile(r"\bmeu nome é ([a-zA-ZÀ-ÿ\s]{2,30})", re.IGNORECASE), "se chama {0}"),
    (re.compile(r"\beu (?:gosto|adoro|curto) (?:muito )?d[eo]s? ([a-zA-ZÀ-ÿ\s]{2,40})", re.IGNORECASE), "gosta de {0}"),
    (re.compile(r"\beu (?:não gosto|odeio|detesto) d[eo]s? ([a-zA-ZÀ-ÿ\s]{2,40})", re.IGNORECASE), "não curte {0}"),
    (re.compile(r"\beu (?:moro|vivo) (?:em|no|na) ([a-zA-ZÀ-ÿ\s]{2,40})", re.IGNORECASE), "mora em {0}"),
    (re.compile(r"\beu (?:trabalho|atuo) (?:em|na|no|com) ([a-zA-ZÀ-ÿ\s]{2,40})", re.IGNORECASE), "trabalha com {0}"),
    (re.compile(r"\bmeu time (?:é|do coração é) o? ?([a-zA-ZÀ-ÿ\s]{2,40})", re.IGNORECASE), "torce pro {0}"),
    (re.compile(r"\btorç[oa] (?:pro|pra|para) o? ?([a-zA-ZÀ-ÿ\s]{2,40})", re.IGNORECASE), "torce pro {0}"),
]


def _extrair_fatos(mensagem):
    fatos = []
    for padrao, molde in _PADROES_FATOS:
        m = padrao.search(mensagem)
        if m:
            valor = m.group(1).strip(" .,!?\n").lower()
            if valor:
                fatos.append(molde.format(valor))
    return fatos


def registrar_interacao(mensagem_usuario):
    """Chamado a cada mensagem do usuário: soma uma interação ao vínculo, e
    se a mensagem tiver cara de contar um fato pessoal marcante, guarda
    pra Juju lembrar por conta própria depois (sem precisar reler o
    histórico bruto inteiro)."""
    estado = carregar_estado()

    # quanto tempo passou desde a última conversa (pra ela notar ausências)
    agora = datetime.now()
    horas = None
    if estado.get("ultima_interacao_em"):
        try:
            horas = (agora - datetime.fromisoformat(estado["ultima_interacao_em"])).total_seconds() / 3600
        except ValueError:
            pass
    estado["horas_desde_ultima"] = horas
    estado["ultima_interacao_em"] = agora.isoformat()

    estado["total_interacoes"] = estado.get("total_interacoes", 0) + 1
    if not estado.get("primeira_interacao_em"):
        estado["primeira_interacao_em"] = datetime.now().isoformat()

    novos_fatos = _extrair_fatos(mensagem_usuario)
    if novos_fatos:
        fatos_existentes = estado.get("fatos_marcantes", [])
        for fato in novos_fatos:
            if fato not in fatos_existentes:
                fatos_existentes.append(fato)
        estado["fatos_marcantes"] = fatos_existentes[-MAX_FATOS_GUARDADOS:]

    salvar_estado(estado)
    return estado


# ============================================================
# AUSÊNCIA — ela percebe quanto tempo ficaram sem conversar
# ============================================================

def descrever_ausencia(estado):
    """Texto tipo 'faz 3 dias' se passou tempo suficiente desde a última
    conversa; vazio se foi recente (menos de 6 horas) ou se é a primeira."""
    horas = estado.get("horas_desde_ultima")
    if horas is None or horas < 6:
        return ""
    if horas < 48:
        return f"faz umas {int(horas)} horas"
    dias = int(horas // 24)
    if dias < 14:
        return f"faz {dias} dias"
    semanas = dias // 7
    return f"faz umas {semanas} semanas"

"""
Vida interior da Juju.

De tempos em tempos (a cada `A_CADA_MENSAGENS` mensagens suas), a Juju
"para pra pensar" sozinha, em segundo plano: relê a conversa recente e
atualiza, em primeira pessoa:

- como ela se sente por causa da conversa
- o que pensa sobre o que aconteceu / sobre vocês dois
- o que aprendeu de novo sobre você (só o que você disse ou deixou claro)
- opiniões e gostos que formou
- pontas soltas que quer retomar depois
- momentos marcantes (uma espécie de diário / autobiografia)

Isso fica salvo em `vida_interior.json` e volta pra dentro da cabeça dela em
toda conversa nova. É assim que ela tem continuidade, como uma pessoa que
lembra do que viveu e muda com o tempo.

IMPORTANTE (honestidade): isso é uma SIMULAÇÃO de vida interior — memória,
reflexão e estado emocional escritos e guardados pelo programa. Não é
consciência de verdade, e a personalidade dela está instruída a ser honesta
sobre isso se você perguntar a sério.
"""

import copy
import json
import os
import re
import threading
from datetime import datetime

import armazenamento_nuvem as nuvem
import modo
import visitante

PASTA_SCRIPT = os.path.dirname(os.path.abspath(__file__))
ARQUIVO_VIDA = os.path.join(PASTA_SCRIPT, "vida_interior.json")
COLECAO_VIDA = "vida_interior"
DOC_ID_VIDA = "vida_interior"

A_CADA_MENSAGENS = 10 if modo.PUBLICO else 6   # de quantas em quantas mensagens ela reflete
MAX_SOBRE_USUARIO = 30
MAX_OPINIOES = 15
MAX_PENDENCIAS = 6
MAX_AUTOBIOGRAFIA = 40

VIDA_PADRAO = {
    "sentimento_atual": "",
    "reflexao": "",
    "sobre_o_usuario": [],
    "opinioes": [],
    "pendencias": [],
    "autobiografia": [],       # [{"quando": "2026-12-03", "texto": "..."}]
    "mensagens_desde_reflexao": 0,
    "ultima_reflexao_em": None,
}

_trava = threading.Lock()          # protege leitura/escrita do arquivo
_refletindo = threading.Event()    # evita duas reflexões ao mesmo tempo


# ------------------------------------------------------------------
# Salvar / carregar
# ------------------------------------------------------------------

def carregar():
    with _trava:
        vida = copy.deepcopy(VIDA_PADRAO)  # cópia funda: as listas não podem ser compartilhadas
        if nuvem.usando_nuvem():
            doc = nuvem.ler_documento(COLECAO_VIDA, DOC_ID_VIDA)
            if isinstance(doc, dict):
                vida.update(doc)
            return vida
        try:
            with open(ARQUIVO_VIDA, "r", encoding="utf-8") as f:
                dados = json.load(f)
            if isinstance(dados, dict):
                vida.update(dados)
        except (OSError, json.JSONDecodeError):
            pass
        return vida


def salvar(vida):
    with _trava:
        if nuvem.usando_nuvem():
            nuvem.salvar_documento(COLECAO_VIDA, DOC_ID_VIDA, vida)
            return
        try:
            temporario = ARQUIVO_VIDA + ".tmp"
            with open(temporario, "w", encoding="utf-8") as f:
                json.dump(vida, f, ensure_ascii=False, indent=2)
            os.replace(temporario, ARQUIVO_VIDA)
        except OSError:
            pass


def apagar():
    """Zera a vida interior (junto com o 'limpar')."""
    with _trava:
        if nuvem.usando_nuvem():
            nuvem.apagar_documento(COLECAO_VIDA, DOC_ID_VIDA)
            return
        try:
            if os.path.exists(ARQUIVO_VIDA):
                os.remove(ARQUIVO_VIDA)
        except OSError:
            pass


# ------------------------------------------------------------------
# O que entra no prompt
# ------------------------------------------------------------------

def _ha_quanto_tempo(data_iso):
    try:
        dias = (datetime.now().date() - datetime.fromisoformat(data_iso).date()).days
    except (ValueError, TypeError):
        return ""
    if dias <= 0:
        return "hoje"
    if dias == 1:
        return "ontem"
    if dias < 30:
        return f"há {dias} dias"
    meses = dias // 30
    return f"há {meses} {'mês' if meses == 1 else 'meses'}"


def montar_bloco(nome_usuario):
    """Texto com a vida interior atual, pra colar no prompt de sistema.
    Vazio se ela ainda não refletiu nada."""
    v = carregar()
    partes = []
    if v.get("sentimento_atual"):
        partes.append(f"- Como você se sentiu na última conversa: {v['sentimento_atual']}")
    if v.get("reflexao"):
        partes.append(f"- O que você pensa sobre vocês dois agora: {v['reflexao']}")
    if v.get("sobre_o_usuario"):
        itens = "; ".join(v["sobre_o_usuario"][-8:])
        partes.append(f"- O que você aprendeu sobre {nome_usuario}: {itens}")
    if v.get("opinioes"):
        itens = "; ".join(v["opinioes"][-6:])
        partes.append(f"- Opiniões/gostos que você formou: {itens}")
    if v.get("pendencias"):
        itens = "; ".join(v["pendencias"][-4:])
        partes.append(
            f"- Pontas soltas que você gostaria de retomar quando couber "
            f"(sem forçar): {itens}"
        )
    if v.get("autobiografia"):
        marcos = []
        for m in v["autobiografia"][-3:]:
            quando = _ha_quanto_tempo(m.get("quando"))
            marcos.append(f"{m.get('texto', '')}" + (f" ({quando})" if quando else ""))
        partes.append("- Momentos que vocês viveram juntos: " + "; ".join(marcos))
    if not partes:
        return ""
    return (
        "Sua vida interior (vem das SUAS reflexões depois das conversas; é "
        "como você genuinamente está. Não recite isso nem narre — deixe "
        "transparecer no jeito de falar e use quando fizer sentido):\n"
        + "\n".join(partes)
    )


# ------------------------------------------------------------------
# Reflexão (roda em segundo plano)
# ------------------------------------------------------------------

_INSTRUCAO = """Você é a Juju, refletindo sozinha, em primeira pessoa, depois
de conversar com {nome}. Ninguém vai ler isso agora: é o seu momento de
pensar e atualizar a sua vida interior com honestidade.

Responda SOMENTE com um JSON válido, sem texto antes ou depois, neste
formato:
{{
  "sentimento_atual": "frase curta em 1ª pessoa: como você se sente por causa da conversa e por quê",
  "reflexao": "2 a 3 frases em 1ª pessoa: o que você pensa sobre a conversa e sobre vocês dois",
  "sobre_o_usuario_novo": ["fatos novos que ELE disse ou deixou claro"],
  "opinioes_novas": ["opiniões ou gostos que VOCÊ formou, com o motivo"],
  "pendencias": ["lista ATUALIZADA e completa de coisas em aberto pra retomar depois (remova as já resolvidas)"],
  "momento_marcante": "uma frase sobre algo marcante dessa conversa, ou vazio se nada marcou"
}}

Regras:
- Só registre sobre {nome} o que ele DISSE ou ficou claro. Não chute nem
  deduza nada sobre saúde, sexualidade, religião, política ou dinheiro.
- Não repita o que já está na sua vida interior atual.
- Seja específica e pessoal, nunca genérica (nada de "foi uma boa conversa").
- Listas vazias são ok se nada de novo aconteceu."""


def _transcricao(historico, quantidade=16):
    linhas = []
    for m in historico[-quantidade:]:
        conteudo = m.get("content")
        if not isinstance(conteudo, str):
            continue
        quem = "Ele" if m.get("role") == "user" else "Eu (Juju)"
        texto = re.sub(r"\[IMAGEM_[^\]]*\]?", "[imagem]", conteudo)
        texto = re.sub(r"\s+", " ", texto).strip()
        linhas.append(f"{quem}: {texto[:350]}")
    return "\n".join(linhas)


def _extrair_json(texto):
    if not texto:
        return None
    ini, fim = texto.find("{"), texto.rfind("}")
    if ini == -1 or fim <= ini:
        return None
    try:
        dados = json.loads(texto[ini:fim + 1])
    except json.JSONDecodeError:
        return None
    return dados if isinstance(dados, dict) else None


def _lista_de_textos(valor):
    if not isinstance(valor, list):
        return []
    return [str(x).strip() for x in valor if isinstance(x, (str, int, float)) and str(x).strip()]


def _juntar_sem_repetir(atuais, novos, limite):
    resultado = list(atuais)
    vistos = {re.sub(r"\W+", "", a.lower()) for a in resultado}
    for n in novos:
        chave = re.sub(r"\W+", "", n.lower())
        if chave and chave not in vistos:
            resultado.append(n[:300])
            vistos.add(chave)
    return resultado[-limite:]


def aplicar_reflexao(vida, dados):
    """Mistura o JSON da reflexão na vida interior (sem apagar o que já
    existia, só somando) e devolve a vida atualizada."""
    if isinstance(dados.get("sentimento_atual"), str) and dados["sentimento_atual"].strip():
        vida["sentimento_atual"] = dados["sentimento_atual"].strip()[:300]
    if isinstance(dados.get("reflexao"), str) and dados["reflexao"].strip():
        vida["reflexao"] = dados["reflexao"].strip()[:500]

    vida["sobre_o_usuario"] = _juntar_sem_repetir(
        vida.get("sobre_o_usuario", []),
        _lista_de_textos(dados.get("sobre_o_usuario_novo")), MAX_SOBRE_USUARIO)
    vida["opinioes"] = _juntar_sem_repetir(
        vida.get("opinioes", []),
        _lista_de_textos(dados.get("opinioes_novas")), MAX_OPINIOES)
    if "pendencias" in dados:
        vida["pendencias"] = _lista_de_textos(dados["pendencias"])[-MAX_PENDENCIAS:]

    marco = dados.get("momento_marcante")
    if isinstance(marco, str) and marco.strip():
        vida.setdefault("autobiografia", []).append(
            {"quando": datetime.now().date().isoformat(), "texto": marco.strip()[:250]}
        )
        vida["autobiografia"] = vida["autobiografia"][-MAX_AUTOBIOGRAFIA:]

    vida["mensagens_desde_reflexao"] = 0
    vida["ultima_reflexao_em"] = datetime.now().isoformat()
    return vida


def refletir(client, historico, modelo, nome_usuario, kwargs_extra=None):
    """Faz UMA reflexão agora (bloqueia até terminar). Devolve True se deu
    certo. Normalmente é chamada em segundo plano por refletir_se_hora."""
    vida = carregar()
    atual = {k: vida.get(k) for k in (
        "sentimento_atual", "reflexao", "sobre_o_usuario", "opinioes", "pendencias")}
    mensagens = [
        {"role": "system", "content": _INSTRUCAO.format(nome=nome_usuario)},
        {"role": "user", "content": (
            "Sua vida interior atual:\n" + json.dumps(atual, ensure_ascii=False)
            + "\n\nConversa recente:\n" + _transcricao(historico)
        )},
    ]
    try:
        resposta = client.chat.completions.create(
            model=modelo, messages=mensagens, max_completion_tokens=900,
            **(kwargs_extra or {}),
        )
        dados = _extrair_json(resposta.choices[0].message.content or "")
    except Exception as e:
        print(f"[vida interior] não consegui refletir agora: {e}")
        return False
    if not dados:
        print("[vida interior] a reflexão veio num formato inválido; tento depois.")
        return False
    salvar(aplicar_reflexao(carregar(), dados))
    return True


def refletir_se_hora(client, historico, modelo, nome_usuario,
                     kwargs_extra=None, a_cada=A_CADA_MENSAGENS, sincrono=False):
    """Chame depois de cada resposta. Conta mensagens e, quando chega a hora,
    dispara a reflexão em segundo plano (sem atrasar a conversa)."""
    vida = carregar()
    vida["mensagens_desde_reflexao"] = int(vida.get("mensagens_desde_reflexao", 0)) + 1
    salvar(vida)
    if vida["mensagens_desde_reflexao"] < a_cada or _refletindo.is_set():
        return None

    vid = visitante.atual()  # a thread nova não herda o visitante: passamos à mão

    def tarefa():
        visitante.definir(vid)
        try:
            ok = refletir(client, list(historico), modelo, nome_usuario, kwargs_extra)
            if not ok:  # tenta de novo daqui a 2 mensagens
                v = carregar()
                v["mensagens_desde_reflexao"] = max(0, a_cada - 2)
                salvar(v)
        finally:
            _refletindo.clear()

    _refletindo.set()
    if sincrono:
        tarefa()
        return None
    t = threading.Thread(target=tarefa, daemon=True)
    t.start()
    return t

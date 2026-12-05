"""
Conhecimento extra da Juju: duas fontes que entram na conversa sozinhas,
só quando têm a ver com o que você acabou de perguntar.

1) PASTA `conhecimento/` — qualquer arquivo .txt, .md, .pdf ou .docx que
   você colocar lá vira conhecimento dela (apostilas, anotações, manuais,
   textos sobre você, o que quiser). Ela busca os trechos certos sozinha.
   Pra "ensinar" algo novo: é só soltar o arquivo na pasta.

2) CONVERSAS ANTIGAS — além das últimas mensagens (que ela sempre vê), ela
   procura no histórico salvo lembranças de semanas atrás que tenham a ver
   com o assunto de agora.

Tudo roda no seu computador, sem gastar chamadas extras de IA.
"""

import os
import re

import busca_texto

PASTA_SCRIPT = os.path.dirname(os.path.abspath(__file__))
PASTA_CONHECIMENTO = os.path.join(PASTA_SCRIPT, "conhecimento")
EXTENSOES = (".txt", ".md", ".pdf", ".docx")

TAMANHO_TRECHO = 900
SOBREPOSICAO = 150
MAX_CHARS_CONHECIMENTO = 1600
MAX_CHARS_LEMBRANCAS = 900

_cache = {"assinatura": None, "trechos": [], "indice": None}


# ------------------------------------------------------------------
# Ler arquivos
# ------------------------------------------------------------------

def _ler_arquivo(caminho):
    ext = os.path.splitext(caminho)[1].lower()
    try:
        if ext in (".txt", ".md"):
            with open(caminho, "r", encoding="utf-8-sig", errors="replace") as f:
                return f.read()
        if ext == ".pdf":
            from pypdf import PdfReader
            leitor = PdfReader(caminho)
            return "\n".join((p.extract_text() or "") for p in leitor.pages)
        if ext == ".docx":
            from docx import Document
            return "\n".join(p.text for p in Document(caminho).paragraphs)
    except Exception as e:
        print(f"[conhecimento] não consegui ler {os.path.basename(caminho)}: {e}")
    return ""


def _dividir(texto, tamanho=TAMANHO_TRECHO, sobreposicao=SOBREPOSICAO):
    """Quebra em trechos de ~tamanho caracteres, preferindo cortar em
    fim de parágrafo/frase."""
    texto = re.sub(r"[ \t]+", " ", texto or "").strip()
    if not texto:
        return []
    trechos, inicio = [], 0
    while inicio < len(texto):
        fim = min(inicio + tamanho, len(texto))
        if fim < len(texto):
            corte = max(
                texto.rfind("\n\n", inicio, fim),
                texto.rfind(". ", inicio, fim),
                texto.rfind("\n", inicio, fim),
            )
            if corte > inicio + tamanho // 2:
                fim = corte + 1
        trecho = texto[inicio:fim].strip()
        if trecho:
            trechos.append(trecho)
        if fim >= len(texto):
            break
        inicio = max(fim - sobreposicao, inicio + 1)
    return trechos


def _arquivos_da_pasta():
    if not os.path.isdir(PASTA_CONHECIMENTO):
        return []
    achados = []
    for raiz, _, nomes in os.walk(PASTA_CONHECIMENTO):
        for nome in nomes:
            if nome.lower().endswith(EXTENSOES) and nome.upper() != "LEIAME.TXT":
                achados.append(os.path.join(raiz, nome))
    return sorted(achados)


def _carregar_indice():
    """(Re)lê a pasta só se algum arquivo mudou."""
    arquivos = _arquivos_da_pasta()
    assinatura = tuple(
        (a, os.path.getmtime(a), os.path.getsize(a)) for a in arquivos
    )
    if assinatura == _cache["assinatura"]:
        return _cache["indice"], _cache["trechos"]

    trechos = []
    for caminho in arquivos:
        nome = os.path.relpath(caminho, PASTA_CONHECIMENTO)
        for t in _dividir(_ler_arquivo(caminho)):
            trechos.append((nome, t))
    indice = busca_texto.Indice([t for _, t in trechos]) if trechos else None
    _cache.update(assinatura=assinatura, trechos=trechos, indice=indice)
    return indice, trechos


def _passa_no_filtro(consulta, comuns):
    termos = len(set(busca_texto.tokenizar(consulta)))
    return comuns >= min(2, termos)


def buscar_conhecimento(pergunta, k=2):
    """Trechos dos seus arquivos que têm a ver com a pergunta:
    [(nome_do_arquivo, trecho)]"""
    indice, trechos = _carregar_indice()
    if not indice:
        return []
    return [
        trechos[i]
        for i, _nota, comuns in indice.buscar(pergunta, k=k)
        if _passa_no_filtro(pergunta, comuns)
    ]


# ------------------------------------------------------------------
# Lembranças de conversas antigas
# ------------------------------------------------------------------

_PADRAO_MARCA = re.compile(r"\[IMAGEM_(?:GERADA|CALCULO):[^\]]*\]?")


def _limpar(texto, limite):
    texto = _PADRAO_MARCA.sub("", texto or "").strip()
    texto = re.sub(r"\s+", " ", texto)
    return texto if len(texto) <= limite else texto[:limite].rstrip() + "…"


def _pares_antigos(historico, janela_recente):
    antigas = historico[:-janela_recente] if janela_recente else list(historico)
    pares, usuario = [], None
    for m in antigas:
        conteudo = m.get("content")
        if not isinstance(conteudo, str):
            continue
        if m.get("role") == "user":
            usuario = conteudo
        elif m.get("role") == "assistant" and usuario is not None:
            pares.append((usuario, conteudo))
            usuario = None
    return pares


def buscar_lembrancas(historico, consulta, janela_recente, k=2):
    pares = _pares_antigos(historico, janela_recente)
    if not pares:
        return []
    indice = busca_texto.Indice([f"{u} {a}" for u, a in pares])
    return [
        pares[i]
        for i, _nota, comuns in indice.buscar(consulta, k=k)
        if _passa_no_filtro(consulta, comuns)
    ]


# ------------------------------------------------------------------
# Montagem pro prompt
# ------------------------------------------------------------------

def montar_contexto_extra(historico, mensagem_usuario, janela_recente):
    """Devolve uma lista (0, 1 ou 2) de mensagens de sistema com o que for
    relevante pra pergunta de agora."""
    mensagem_usuario = (mensagem_usuario or "").strip()
    if len(mensagem_usuario) < 4:
        return []

    extras = []

    try:
        achados = buscar_conhecimento(mensagem_usuario)
    except Exception as e:
        print(f"[conhecimento] erro na busca: {e}")
        achados = []
    if achados:
        texto, usado = [], 0
        for nome, trecho in achados:
            pedaco = f"[{nome}] {_limpar(trecho, 800)}"
            if usado + len(pedaco) > MAX_CHARS_CONHECIMENTO:
                break
            texto.append(pedaco)
            usado += len(pedaco)
        if texto:
            extras.append({"role": "system", "content": (
                "Trechos dos arquivos de conhecimento do usuário que parecem "
                "ter a ver com a pergunta. Use se ajudarem de verdade (e "
                "diga de onde veio quando for útil); ignore se não "
                "tiverem a ver:\n" + "\n---\n".join(texto)
            )})

    try:
        lembrancas = buscar_lembrancas(historico, mensagem_usuario, janela_recente)
    except Exception as e:
        print(f"[conhecimento] erro nas lembranças: {e}")
        lembrancas = []
    if lembrancas:
        linhas, usado = [], 0
        for u, a in lembrancas:
            linha = f"- Ele: {_limpar(u, 220)} | Você: {_limpar(a, 260)}"
            if usado + len(linha) > MAX_CHARS_LEMBRANCAS:
                break
            linhas.append(linha)
            usado += len(linha)
        if linhas:
            extras.append({"role": "system", "content": (
                "Lembranças de conversas ANTIGAS suas com o usuário que "
                "parecem ter a ver com o assunto de agora. Só mencione se "
                "fizer sentido, de forma natural (tipo 'lembra quando a "
                "gente falou disso?'); não force:\n" + "\n".join(linhas)
            )})

    return extras

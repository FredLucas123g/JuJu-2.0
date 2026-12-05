"""
Ferramentas que a Juju pode usar durante a conversa: busca de texto (via
Google e outros motores), busca de notícias, resumos da Wikipédia, e leitura
de páginas completas — tudo gratuito, sem precisar de chave de API extra.
"""

import sys
import modo
import time
import json
import re
import random
import urllib.request
import urllib.parse
import urllib.error

try:
    from ddgs import DDGS
except ImportError:
    print("❌ Biblioteca 'ddgs' não encontrada.")
    print("   Instale com: pip install ddgs")
    sys.exit(1)


# ============================================================
# FUNÇÕES DE BUSCA
# ============================================================

def _com_retentativas(func_busca, tentativas=2, espera_segundos=0.7):
    """Executa uma função de busca com algumas tentativas, já que buscas
    gratuitas às vezes falham por instabilidade passageira (não por falta
    de resultado de verdade). Poucas tentativas e espera curta, pra não
    deixar a resposta demorada demais quando algo falha em sequência."""
    ultimo_erro = None
    for tentativa in range(tentativas):
        try:
            return func_busca(), None
        except Exception as e:
            ultimo_erro = e
            if tentativa < tentativas - 1:
                time.sleep(espera_segundos)
    return None, ultimo_erro


def _simplificar_consulta(consulta):
    """Gera uma versão mais simples/curta da busca, pra tentar de novo
    automaticamente quando a busca original não encontrar nada."""
    palavras_descartaveis = {
        "de", "da", "do", "das", "dos", "e", "o", "a", "os", "as", "em",
        "um", "uma", "que", "pra", "para", "com", "por", "sobre",
    }
    palavras = [p for p in consulta.split() if p.lower() not in palavras_descartaveis]
    return " ".join(palavras[:8]) if palavras else consulta


def buscar_na_internet(consulta, max_resultados=10):
    """Busca geral na internet — usa seleção automática do motor mais
    estável no momento (Google, Bing, DuckDuckGo, etc). Se a primeira busca
    não trouxer nada, tenta automaticamente de novo com uma versão mais
    simples da pergunta, antes de desistir."""

    def _buscar(termo):
        return list(DDGS().text(termo, max_results=max_resultados, backend="auto"))

    resultados, erro = _com_retentativas(lambda: _buscar(consulta))

    # se não veio nada (sem erro técnico, só zero resultado), tenta de novo
    # com uma versão mais simples da busca antes de desistir
    if erro is None and not resultados:
        consulta_simples = _simplificar_consulta(consulta)
        if consulta_simples.lower() != consulta.lower():
            resultados, erro = _com_retentativas(lambda: _buscar(consulta_simples))

    if erro is not None:
        return (
            f"A busca falhou depois de algumas tentativas ({erro}). "
            f"Tente reformular a pesquisa com palavras diferentes."
        )

    if not resultados:
        return (
            "Nenhum resultado encontrado, mesmo tentando uma versão mais "
            "simples da busca. Tente termos bem diferentes, ou use a "
            "ferramenta de notícias se for algo recente."
        )

    partes = []
    for i, r in enumerate(resultados, start=1):
        titulo = r.get("title", "Sem título")
        link = r.get("href", "")
        resumo = r.get("body", "")
        partes.append(f"{i}. {titulo}\n   {resumo}\n   Fonte: {link}")

    return "\n\n".join(partes)


def buscar_noticias(consulta, max_resultados=8):
    """Busca notícias recentes sobre um assunto. Se não achar nada, tenta
    de novo com uma versão mais simples da busca, e por fim cai pra busca
    geral (às vezes o resultado está indexado como página comum, não como
    notícia formal)."""

    def _buscar_noticias(termo):
        return list(DDGS().news(termo, max_results=max_resultados, backend="auto"))

    resultados, erro = _com_retentativas(lambda: _buscar_noticias(consulta))

    if erro is None and not resultados:
        consulta_simples = _simplificar_consulta(consulta)
        if consulta_simples.lower() != consulta.lower():
            resultados, erro = _com_retentativas(lambda: _buscar_noticias(consulta_simples))

    if erro is not None:
        return (
            f"A busca de notícias falhou depois de algumas tentativas ({erro}). "
            f"Tente reformular a pesquisa, ou use a busca geral em vez da de notícias."
        )

    if not resultados:
        # cai pra busca geral como último recurso antes de desistir de vez
        resultado_geral = buscar_na_internet(consulta, max_resultados=8)
        if "Nenhum resultado encontrado" not in resultado_geral and "falhou" not in resultado_geral:
            return (
                "Não achei nada na busca de notícias específica, mas a busca "
                f"geral trouxe isto:\n\n{resultado_geral}"
            )
        return (
            "Nenhuma notícia encontrada para esse assunto, mesmo tentando "
            "termos mais simples e a busca geral. Tente reformular bastante "
            "a pergunta."
        )

    partes = []
    for i, r in enumerate(resultados, start=1):
        titulo = r.get("title", "Sem título")
        data = r.get("date", "")
        fonte = r.get("source", "")
        resumo = r.get("body", "")
        link = r.get("url", "")
        partes.append(f"{i}. [{data}] {titulo} ({fonte})\n   {resumo}\n   Fonte: {link}")

    return "\n\n".join(partes)


def ler_pagina(url, max_caracteres=8000):
    """Lê o conteúdo completo (texto) de uma página, a partir da URL."""
    if modo.PUBLICO and not modo.ligado("JUJU_LER_PAGINA_PUBLICO"):
        # segurança: num site aberto, deixar o servidor abrir qualquer
        # endereço que o visitante pedir permitiria acessar redes internas
        return "Ler páginas inteiras não está disponível neste site. Use os resultados da busca."

    def _extrair():
        pagina = DDGS().extract(url, fmt="text_plain")
        return pagina.get("content", "") if isinstance(pagina, dict) else str(pagina)

    conteudo, erro = _com_retentativas(_extrair, tentativas=2)
    if erro is not None:
        return f"Não foi possível ler essa página agora ({erro}). Tente outra fonte da busca."

    if not conteudo:
        return "Não consegui extrair conteúdo dessa página. Tente outra fonte da busca."

    if len(conteudo) > max_caracteres:
        conteudo = conteudo[:max_caracteres] + "\n\n[...conteúdo truncado, a página é muito longa...]"

    return conteudo


def buscar_wikipedia(consulta, idioma="pt"):
    """Busca um resumo direto e confiável da Wikipédia sobre um assunto —
    ótimo pra perguntas de conhecimento geral (o que é, quem foi, definições,
    conceitos, etc). Usa a API oficial e gratuita da Wikipédia."""

    cabecalhos = {"User-Agent": "JujuAssistente/1.0 (uso pessoal, sem fins comerciais)"}

    def _buscar():
        # 1) acha o título exato do artigo mais relevante
        url_busca = (
            f"https://{idioma}.wikipedia.org/w/api.php?action=opensearch"
            f"&search={urllib.parse.quote(consulta)}&limit=1&namespace=0&format=json"
        )
        req = urllib.request.Request(url_busca, headers=cabecalhos)
        with urllib.request.urlopen(req, timeout=8) as resp:
            dados = json.loads(resp.read().decode("utf-8"))

        titulos = dados[1] if len(dados) > 1 else []
        if not titulos:
            return None
        titulo = titulos[0]

        # 2) pega o resumo desse artigo
        url_resumo = (
            f"https://{idioma}.wikipedia.org/api/rest_v1/page/summary/"
            f"{urllib.parse.quote(titulo)}"
        )
        req2 = urllib.request.Request(url_resumo, headers=cabecalhos)
        with urllib.request.urlopen(req2, timeout=8) as resp2:
            return json.loads(resp2.read().decode("utf-8"))

    resultado, erro = _com_retentativas(_buscar, tentativas=2)

    if erro is not None:
        return f"Não foi possível acessar a Wikipédia agora ({erro}). Tente a busca geral."

    if not resultado:
        return (
            f"Não encontrei um artigo da Wikipédia em {idioma} sobre esse assunto. "
            f"Tente reformular, buscar em outro idioma, ou usar a busca geral."
        )

    titulo = resultado.get("title", "")
    extrato = resultado.get("extract", "")
    link = resultado.get("content_urls", {}).get("desktop", {}).get("page", "")

    if not extrato:
        return "Encontrei o artigo na Wikipédia, mas não consegui extrair um resumo dele."

    return f"{titulo}\n\n{extrato}\n\nFonte: {link}"


# Mesma estratégia de marcador já usada em MARCADOR_IMAGEM_CALCULO: a URL
# é longa e cheia de caracteres codificados (%20, etc), e modelos de IA
# menores/mais rápidos (como o usado aqui) às vezes "re-digitam" a URL de
# memória ao escrever a resposta final, em vez de copiá-la, corrompendo
# caracteres no meio do caminho (ex: "pollinations" virando "pollantes").
# Com um marcador curto e simples, a chance de erro de transcrição cai
# drasticamente — e o código (juju.py) ainda captura a URL real
# diretamente do resultado da ferramenta, sem depender da IA de jeito
# nenhum pra reproduzi-la corretamente (veja imagem_gerada_capturada).
MARCADOR_IMAGEM_GERADA = "[IMAGEM_GERADA:{url}]"
_PADRAO_MARCADOR_IMAGEM_GERADA = re.compile(r"\[IMAGEM_GERADA:(.*?)\]")


def extrair_imagem_gerada(texto_resposta):
    """Detecta se a resposta final da IA contém a marca de imagem gerada
    (colocada por gerar_imagem) e devolve (texto_sem_marca, url_ou_None)."""
    m = _PADRAO_MARCADOR_IMAGEM_GERADA.search(texto_resposta or "")
    if not m:
        return texto_resposta, None
    url = m.group(1).strip()
    texto_limpo = _PADRAO_MARCADOR_IMAGEM_GERADA.sub("", texto_resposta).strip()
    return texto_limpo, url


def gerar_imagem(descricao, orientacao="quadrada"):
    """Gera uma imagem a partir de uma descrição em texto (veja imagens.py:
    OpenAI gpt-image-1 se houver OPENAI_API_KEY, senão Pollinations). A
    imagem é salva em disco e a resposta pra IA traz um marcador curto com o
    endereço local (/imagens/arquivo) — nunca uma URL longa que ela possa
    reescrever errado."""
    import imagens

    if modo.PUBLICO and not modo.ligado("JUJU_IMAGENS_PUBLICO"):
        return (
            "A geração de imagens não está disponível neste site. Explique "
            "isso ao usuário de forma simpática e ofereça descrever a cena "
            "em palavras."
        )
    try:
        nome_arquivo, _provedor = imagens.gerar(descricao, orientacao)
    except imagens.ErroImagem as e:
        return (
            f"Não consegui gerar a imagem: {e}. Explique ao usuário, em "
            f"português simples, o motivo e o que ele pode fazer pra "
            f"resolver (repasse as instruções acima, sem inventar nada). "
            f"Não prometa tentar de novo se o motivo for pagamento, saldo "
            f"ou chave."
        )
    marcador = MARCADOR_IMAGEM_GERADA.format(url=f"/imagens/{nome_arquivo}")
    return (
        f'Imagem gerada com sucesso a partir da descrição "{descricao}". '
        f"A imagem já está pronta. Inclua esta marca EXATA, sozinha numa "
        f"linha própria, sem nada ao redor dela, na sua resposta final — "
        f"NÃO escreva nenhuma URL você mesma, apenas copie e cole esta "
        f"marca exatamente como está: {marcador}"
    )


# ============================================================
# CÁLCULO COM PRECISÃO TOTAL + RENDERIZAÇÃO COMO IMAGEM
# ============================================================
#
# Duas ideias separadas aqui:
# 1) A conta é feita de verdade em Python (via árvore sintática segura,
#    não um "eval" cru) — nunca é a IA "chutando" o resultado de cabeça.
#    Isso garante precisão total, mesmo em contas grandes ou com muitas
#    casas decimais.
# 2) O resultado vira uma imagem estilizada (gerada localmente com
#    Pillow — nada de IA generativa aqui, que não seria confiável pra
#    reproduzir números exatos) — assim a resposta final não depende de
#    caracteres de formatação tipo "*" ou LaTeX quebrado.

import ast
import operator
import math
import os
import tempfile

def _potencia_segura(base, expoente):
    """Igual a base ** expoente, mas recusa contas absurdas (tipo 9**9**9)
    que travariam o computador/servidor."""
    if isinstance(base, int) and isinstance(expoente, int) and expoente > 0:
        if abs(base) > 1 and base.bit_length() * expoente > 20000:
            raise ValueError("número grande demais pra calcular")
    elif abs(expoente) > 10000:
        raise ValueError("expoente grande demais")
    return operator.pow(base, expoente)


_OPERADORES_PERMITIDOS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: _potencia_segura,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

_FUNCOES_E_CONSTANTES_PERMITIDAS = {
    "sqrt": math.sqrt, "raiz": math.sqrt,
    "log": math.log10, "ln": math.log,
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "abs": abs, "round": round,
    "pi": math.pi, "e": math.e,
}


def _avaliar_no_seguro(no):
    """Percorre a árvore sintática da expressão avaliando só o que é
    explicitamente permitido — nunca executa código arbitrário (diferente
    de um `eval()` cru, que seria um risco de segurança)."""
    if isinstance(no, ast.Expression):
        return _avaliar_no_seguro(no.body)
    if isinstance(no, ast.Constant):
        if isinstance(no.value, (int, float)):
            return no.value
        raise ValueError("valor não numérico na expressão")
    if isinstance(no, ast.BinOp):
        operador = _OPERADORES_PERMITIDOS.get(type(no.op))
        if operador is None:
            raise ValueError("operador não permitido")
        return operador(_avaliar_no_seguro(no.left), _avaliar_no_seguro(no.right))
    if isinstance(no, ast.UnaryOp):
        operador = _OPERADORES_PERMITIDOS.get(type(no.op))
        if operador is None:
            raise ValueError("operador não permitido")
        return operador(_avaliar_no_seguro(no.operand))
    if isinstance(no, ast.Call):
        nome_funcao = no.func.id if isinstance(no.func, ast.Name) else None
        funcao = _FUNCOES_E_CONSTANTES_PERMITIDAS.get(nome_funcao)
        if not callable(funcao):
            raise ValueError(f"função '{nome_funcao}' não permitida")
        argumentos = [_avaliar_no_seguro(a) for a in no.args]
        return funcao(*argumentos)
    if isinstance(no, ast.Name):
        valor = _FUNCOES_E_CONSTANTES_PERMITIDAS.get(no.id)
        if valor is None:
            raise ValueError(f"nome '{no.id}' não reconhecido")
        return valor
    raise ValueError("expressão contém algo não suportado")


def _normalizar_expressao(expressao):
    """Converte notações comuns em português/informal pro formato que o
    Python entende (x -> *, vírgula decimal -> ponto, porcentagem, etc)."""
    texto = expressao.strip()
    texto = texto.replace("×", "*").replace("÷", "/").replace("^", "**")
    # "N% de M" / "N% of M" -> (N/100)*M — antes de qualquer outra troca,
    # pra não conflitar com o "de" de outras expressões
    texto = re.sub(
        r"(\d+(?:[.,]\d+)?)\s*%\s*(?:de|of)\s*(\d+(?:[.,]\d+)?)",
        r"((\1/100)*\2)",
        texto, flags=re.IGNORECASE,
    )
    # "N%" isolado (sem "de" na frente) -> (N/100)
    texto = re.sub(r"(\d+(?:[.,]\d+)?)\s*%", r"(\1/100)", texto)
    # "x" só quando claramente usado como multiplicação entre números
    # (evita mexer em outras letras/nomes por engano)
    texto = re.sub(r"(?<=[\d\)])\s*[xX]\s*(?=[\d\(])", "*", texto)
    # vírgula decimal (ex: "2,5") -> ponto, sem mexer em possíveis
    # separadores de milhar (heurística simples: vírgula entre dígitos)
    texto = re.sub(r"(?<=\d),(?=\d)", ".", texto)
    return texto


def calcular_com_precisao(expressao):
    """Avalia uma expressão matemática com precisão total, usando Python
    de verdade por baixo dos panos (nunca a IA 'chutando' o resultado)."""
    expressao_normalizada = _normalizar_expressao(expressao)
    try:
        arvore = ast.parse(expressao_normalizada, mode="eval")
        return _avaliar_no_seguro(arvore)
    except Exception as e:
        raise ValueError(f"não consegui calcular '{expressao}': {e}")


def _formatar_numero(valor):
    """Formata o resultado de forma legível: inteiro sem '.0', decimal
    limitado a poucas casas sem zeros à toa no final."""
    if isinstance(valor, float):
        if valor.is_integer():
            return str(int(valor))
        texto = f"{valor:.6f}".rstrip("0").rstrip(".")
        return texto
    return str(valor)


PASTA_IMAGENS_CALCULO = os.path.join(tempfile.gettempdir(), "juju_calculos")
os.makedirs(PASTA_IMAGENS_CALCULO, exist_ok=True)

# mesma paleta roxo/preto usada no resto do app (juju_gui.py / style.css)
_COR_FUNDO_CALCULO = (10, 5, 16)
_COR_ACENTO_CALCULO = (108, 43, 217)
_COR_TEXTO_CALCULO = (240, 230, 255)
_COR_LINHA_CALCULO = (60, 30, 100)


def _carregar_fonte(tamanho, negrito=False):
    """Tenta algumas fontes comuns (Windows, Linux, e o pacote que o
    Pillow já traz) até achar uma que funcione — sem isso, o Pillow usa
    uma fonte bitmap minúscula e feia como último recurso."""
    from PIL import ImageFont

    candidatos = [
        "consolab.ttf" if negrito else "consola.ttf",       # Windows (Consolas)
        "arialbd.ttf" if negrito else "arial.ttf",           # Windows (Arial)
        "DejaVuSans-Bold.ttf" if negrito else "DejaVuSans.ttf",  # Linux/embutida no Pillow
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if negrito else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for candidato in candidatos:
        try:
            return ImageFont.truetype(candidato, tamanho)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def _renderizar_calculo_como_imagem(expressao_original, resultado):
    """Desenha a expressão e o resultado numa imagem limpa e estilizada
    (sem depender de LaTeX ou markdown), no mesmo visual roxo/preto do
    resto do app. Devolve o caminho do arquivo PNG salvo."""
    from PIL import Image, ImageDraw

    texto_resultado = _formatar_numero(resultado)
    largura, altura = 640, 300

    imagem = Image.new("RGB", (largura, altura), _COR_FUNDO_CALCULO)
    desenho = ImageDraw.Draw(imagem)

    fonte_expressao = _carregar_fonte(26)
    fonte_resultado = _carregar_fonte(56, negrito=True)
    fonte_rotulo = _carregar_fonte(14)

    # rótulo pequeno no topo
    rotulo = "CÁLCULO"
    bbox_rotulo = desenho.textbbox((0, 0), rotulo, font=fonte_rotulo)
    desenho.text(
        ((largura - (bbox_rotulo[2] - bbox_rotulo[0])) / 2, 28),
        rotulo, font=fonte_rotulo, fill=_COR_ACENTO_CALCULO,
    )

    # expressão original (pode quebrar em mais de uma linha se for longa)
    bbox_expr = desenho.textbbox((0, 0), expressao_original, font=fonte_expressao)
    largura_expr = bbox_expr[2] - bbox_expr[0]
    if largura_expr > largura - 80:
        # reduz a fonte um pouco pra expressões mais longas caberem
        fonte_expressao = _carregar_fonte(20)
        bbox_expr = desenho.textbbox((0, 0), expressao_original, font=fonte_expressao)
        largura_expr = bbox_expr[2] - bbox_expr[0]
    desenho.text(
        ((largura - largura_expr) / 2, 64),
        expressao_original, font=fonte_expressao, fill=_COR_TEXTO_CALCULO,
    )

    # linha divisória
    desenho.line([(70, 140), (largura - 70, 140)], fill=_COR_LINHA_CALCULO, width=2)

    # resultado, em destaque
    bbox_res = desenho.textbbox((0, 0), texto_resultado, font=fonte_resultado)
    largura_res = bbox_res[2] - bbox_res[0]
    if largura_res > largura - 60:
        fonte_resultado = _carregar_fonte(38, negrito=True)
        bbox_res = desenho.textbbox((0, 0), texto_resultado, font=fonte_resultado)
        largura_res = bbox_res[2] - bbox_res[0]
    desenho.text(
        ((largura - largura_res) / 2, 175),
        texto_resultado, font=fonte_resultado, fill=_COR_ACENTO_CALCULO,
    )

    nome_arquivo = f"calculo_{random.randint(100000, 999999)}.png"
    caminho = os.path.join(PASTA_IMAGENS_CALCULO, nome_arquivo)
    imagem.save(caminho)
    return caminho


MARCADOR_IMAGEM_CALCULO = "[IMAGEM_CALCULO:{caminho}]"
_PADRAO_MARCADOR_IMAGEM_CALCULO = re.compile(r"\[IMAGEM_CALCULO:(.*?)\]")


def extrair_imagem_calculo(texto_resposta):
    """Detecta se a resposta final da IA contém a marca de imagem de
    cálculo (colocada por resolver_calculo) e devolve
    (texto_sem_marca, caminho_da_imagem_ou_None). Usado pelos três apps
    (terminal, gráfico, web) pra saber quando e o que exibir como imagem."""
    m = _PADRAO_MARCADOR_IMAGEM_CALCULO.search(texto_resposta or "")
    if not m:
        return texto_resposta, None
    caminho = m.group(1).strip()
    texto_limpo = _PADRAO_MARCADOR_IMAGEM_CALCULO.sub("", texto_resposta).strip()
    return texto_limpo, caminho


def resolver_calculo(expressao):
    """Ferramenta principal: calcula com precisão total (Python de
    verdade) e gera uma imagem limpa do resultado. Devolve pra IA um texto
    com o resultado exato e um marcador especial que os apps (terminal,
    gráfico, web) sabem transformar na imagem de verdade."""
    try:
        resultado = calcular_com_precisao(expressao)
    except ValueError as e:
        return f"Erro ao calcular: {e}. Peça pro usuário reformular a expressão."

    texto_resultado = _formatar_numero(resultado)
    try:
        caminho_imagem = _renderizar_calculo_como_imagem(expressao, resultado)
        marcador = MARCADOR_IMAGEM_CALCULO.format(caminho=caminho_imagem)
        return (
            f"Calculado com precisão total: {expressao} = {texto_resultado}. "
            f"Imagem do cálculo já gerada — inclua esta marca exata, sozinha "
            f"numa linha própria, sem nada ao redor dela, na sua resposta "
            f"final: {marcador}"
        )
    except Exception:
        # se a geração da imagem falhar por algum motivo, ainda assim
        # devolve o resultado certo em texto — melhor isso do que travar
        return f"Calculado com precisão total: {expressao} = {texto_resultado}."


# ============================================================
# DESCRIÇÕES DAS FERRAMENTAS (formato que a IA entende)
# ============================================================

DEFINICAO_FERRAMENTA_BUSCA = {
    "type": "function",
    "function": {
        "name": "buscar_na_internet",
        "description": (
            "Busca geral na internet (prioriza Google). Use pra dados "
            "atuais ou que você não tenha certeza absoluta."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "consulta": {"type": "string", "description": "O que pesquisar."}
            },
            "required": ["consulta"],
        },
    },
}

DEFINICAO_FERRAMENTA_WIKIPEDIA = {
    "type": "function",
    "function": {
        "name": "buscar_wikipedia",
        "description": (
            "Resumo da Wikipédia. Ideal pra conhecimento geral: o que é, "
            "quem foi, definições, conceitos, biografias, história."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "consulta": {"type": "string", "description": "Assunto a buscar."},
                "idioma": {"type": "string", "description": "'pt' por padrão, 'en' se precisar."},
            },
            "required": ["consulta"],
        },
    },
}

DEFINICAO_FERRAMENTA_NOTICIAS = {
    "type": "function",
    "function": {
        "name": "buscar_noticias",
        "description": "Notícias recentes sobre um assunto: eventos atuais, esportes, política, economia.",
        "parameters": {
            "type": "object",
            "properties": {
                "consulta": {"type": "string", "description": "Assunto das notícias."}
            },
            "required": ["consulta"],
        },
    },
}

DEFINICAO_FERRAMENTA_LER_PAGINA = {
    "type": "function",
    "function": {
        "name": "ler_pagina",
        "description": "Lê o conteúdo completo de uma página a partir da URL, quando o resumo da busca não for suficiente.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "URL completa da página."}
            },
            "required": ["url"],
        },
    },
}

DEFINICAO_FERRAMENTA_GERAR_IMAGEM = {
    "type": "function",
    "function": {
        "name": "gerar_imagem",
        "description": (
            "Gera uma imagem a partir de uma descrição em texto (text-to-image). "
            "Use quando o usuário pedir pra desenhar, criar, gerar ou ilustrar "
            "algo visualmente. Se o usuário pedir pra ALTERAR uma imagem que "
            "você acabou de gerar (ex: 'agora deixa o gato azul', 'muda o "
            "fundo pra noite'), chame a ferramenta de novo com a descrição "
            "anterior COMPLETA já com a mudança aplicada, mantendo todo o "
            "resto igual."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "descricao": {
                    "type": "string",
                    "description": (
                        "Tradução literal e completa do pedido do usuário para "
                        "inglês (não escreva em português). REGRAS OBRIGATÓRIAS: "
                        "(1) Mantenha EXATAMENTE o mesmo sujeito que o usuário "
                        "pediu — se ele pediu 'gato', a descrição tem que conter "
                        "'cat', nunca outro animal parecido (raposa, cachorro, "
                        "etc). (2) Mantenha TODOS os elementos citados: local "
                        "('no espaço' -> 'in outer space'), roupa/acessório "
                        "('capacete de astronauta' -> 'astronaut helmet'), ação, "
                        "cor, quantidade. (3) NÃO invente nem troque nada que o "
                        "usuário não pediu — não mude a espécie do animal, não "
                        "mude o cenário, não adicione um estilo (cute, mascote, "
                        "cartoon fofinho) a menos que o usuário tenha pedido "
                        "esse estilo. (4) Antes de escrever, releia o pedido "
                        "original do usuário palavra por palavra e confirme que "
                        "cada palavra-chave dele apareceu na tradução."
                    ),
                },
                "orientacao": {
                    "type": "string",
                    "enum": ["quadrada", "retrato", "paisagem"],
                    "description": "Formato da imagem. 'quadrada' por padrão, 'retrato' pra pessoas/objetos verticais, 'paisagem' pra cenários largos.",
                },
            },
            "required": ["descricao"],
        },
    },
}

DEFINICAO_FERRAMENTA_CALCULO = {
    "type": "function",
    "function": {
        "name": "resolver_calculo",
        "description": (
            "Resolve QUALQUER cálculo matemático com precisão total (feito "
            "de verdade em Python, não estimado) e gera uma imagem limpa "
            "do resultado. Use sempre que o usuário pedir uma conta, "
            "porcentagem, equação simples, ou qualquer operação numérica — "
            "mesmo que pareça simples."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "expressao": {
                    "type": "string",
                    "description": (
                        "A expressão matemática a calcular, em notação "
                        "comum (ex: '15% de 340' vira '340*0.15', '25 x 4', "
                        "'raiz(144)', '2^10')."
                    ),
                },
            },
            "required": ["expressao"],
        },
    },
}

# Mapa nome -> função real, usado para executar o que a IA pediu
FERRAMENTAS_DISPONIVEIS = {
    "buscar_na_internet": buscar_na_internet,
    "buscar_wikipedia": buscar_wikipedia,
    "buscar_noticias": buscar_noticias,
    "ler_pagina": ler_pagina,
    "gerar_imagem": gerar_imagem,
    "resolver_calculo": resolver_calculo,
}

# Lista de definições, passada pra API da IA
TODAS_DEFINICOES = [
    DEFINICAO_FERRAMENTA_BUSCA,
    DEFINICAO_FERRAMENTA_WIKIPEDIA,
    DEFINICAO_FERRAMENTA_NOTICIAS,
    DEFINICAO_FERRAMENTA_LER_PAGINA,
    DEFINICAO_FERRAMENTA_GERAR_IMAGEM,
    DEFINICAO_FERRAMENTA_CALCULO,
]


if modo.PUBLICO:
    _BLOQUEADAS_NO_PUBLICO = set()
    if not modo.ligado("JUJU_LER_PAGINA_PUBLICO"):
        _BLOQUEADAS_NO_PUBLICO.add("ler_pagina")
    if not modo.ligado("JUJU_IMAGENS_PUBLICO"):
        _BLOQUEADAS_NO_PUBLICO.add("gerar_imagem")
    TODAS_DEFINICOES = [
        d for d in TODAS_DEFINICOES
        if d["function"]["name"] not in _BLOQUEADAS_NO_PUBLICO
    ]


def descrever_acao(nome_ferramenta, argumentos):
    """Gera uma frase curta pra mostrar ao usuário o que a Juju está fazendo."""
    if nome_ferramenta == "buscar_na_internet":
        return f"🔎 pesquisando (Google): {argumentos.get('consulta', '')}"
    if nome_ferramenta == "buscar_wikipedia":
        return f"📚 consultando a Wikipédia: {argumentos.get('consulta', '')}"
    if nome_ferramenta == "buscar_noticias":
        return f"📰 buscando notícias: {argumentos.get('consulta', '')}"
    if nome_ferramenta == "ler_pagina":
        return f"📄 lendo página: {argumentos.get('url', '')}"
    if nome_ferramenta == "gerar_imagem":
        return f"🎨 gerando imagem: {argumentos.get('descricao', '')}"
    if nome_ferramenta == "resolver_calculo":
        return f"🧮 calculando: {argumentos.get('expressao', '')}"
    return f"⚙️ usando {nome_ferramenta}..."


# ============================================================
# DETECÇÃO DE PERGUNTAS QUE EXIGEM BUSCA
# ============================================================

# Se a mensagem do usuário contiver qualquer uma dessas palavras/expressões,
# a Juju é OBRIGADA a pesquisar antes de responder (não fica só a critério
# da IA decidir sozinha).
PALAVRAS_GATILHO_BUSCA = [
    "quem ganhou", "quem venceu", "quem é o atual", "quem foi eleito",
    "quem é o presidente", "quem é o campeão", "resultado", "resultados",
    "placar", "notícia", "notícias", "aconteceu", "aconteceram",
    "campeão", "campeã", "vencedor", "vencedora", "eleição", "eleições",
    "quanto custa", "quanto está", "cotação", "preço do", "preço da",
    "previsão do tempo", "tempo hoje", "clima hoje", "vai chover",
    "quando foi", "quando será", "quando vai ser", "quando sai",
    "última", "último", "recente", "recentes", "esse ano", "este ano",
    "hoje", "agora", "atualmente", "atual", "ao vivo", "lançou", "lançamento",
    # perguntas de conhecimento geral, boas candidatas pra Wikipédia
    "o que é", "o que foi", "o que são", "quem foi", "quem é",
    "quem inventou", "quem criou", "quem descobriu", "significado de",
    "definição de", "defina", "explica o que é", "explique o que é",
    "conceito de", "história de", "história do", "biografia de",
]


def precisa_de_busca(mensagem):
    """Verifica (por palavras-chave) se a pergunta provavelmente exige
    informação atual/real — e portanto deve forçar uma busca."""
    texto = mensagem.lower()
    return any(palavra in texto for palavra in PALAVRAS_GATILHO_BUSCA)


PALAVRAS_GATILHO_IMAGEM = [
    "desenha", "desenhe", "desenhar", "cria uma imagem", "criar uma imagem",
    "crie uma imagem", "gera uma imagem", "gerar uma imagem", "gere uma imagem",
    "faz uma imagem", "faça uma imagem", "ilustra", "ilustre", "ilustrar",
    "faz um desenho", "faça um desenho", "cria um desenho", "cria uma ilustração",
    "gera uma foto", "gere uma foto", "cria uma foto de", "imagem de um",
    "imagem de uma", "desenho de um", "desenho de uma",
]


def precisa_de_imagem(mensagem):
    """Verifica (por palavras-chave) se o pedido é claramente pra gerar
    uma imagem — e portanto deve forçar o uso da ferramenta de geração."""
    if modo.PUBLICO and not modo.ligado("JUJU_IMAGENS_PUBLICO"):
        return False
    texto = mensagem.lower()
    return any(palavra in texto for palavra in PALAVRAS_GATILHO_IMAGEM)


# expressões com números e operadores (ex: "25 x 4", "15% de 340", "2^10")
_PADRAO_EXPRESSAO_NUMERICA = re.compile(
    r"\d\s*[\+\-\*x×÷/\^%]\s*\d|raiz\s*(quadrada|cúbica)?\s*de\s*\d|\d\s*%\s*de\s*\d",
    re.IGNORECASE,
)

PALAVRAS_GATILHO_CALCULO = [
    "quanto é", "quanto dá", "quanto da", "calcula", "calcule", "calcular",
    "resolve essa conta", "resolva essa conta", "qual o resultado de",
    "quanto fica", "quanto vale", "porcentagem de", "regra de três",
]


def precisa_de_calculo(mensagem):
    """Verifica se a mensagem tem cara de pedido de conta matemática —
    seja por palavra-chave, seja pela cara de uma expressão numérica —
    e portanto deve forçar o uso da ferramenta de cálculo com precisão."""
    texto = mensagem.lower()
    if any(palavra in texto for palavra in PALAVRAS_GATILHO_CALCULO):
        return True
    return bool(_PADRAO_EXPRESSAO_NUMERICA.search(texto))


# ============================================================
# DETECÇÃO DE "CHAMADAS DE FUNÇÃO FALSAS"
# ============================================================

# Às vezes o modelo, em vez de usar o mecanismo de verdade de tool calling,
# escreve algo como "<function=buscar_noticias{...}></function>" como se
# fosse texto normal de resposta. Isso é sempre um erro — nunca uma resposta
# válida — e precisa ser detectado pra forçar uma correção.
_PADRAO_CHAMADA_FALSA = re.compile(
    r"<function[=(]|<\|?function_call|function_call>|</function>",
    re.IGNORECASE,
)


def parece_chamada_de_funcao_falsa(texto):
    """Detecta se um texto de resposta é, na verdade, uma tentativa mal
    formatada de chamar uma ferramenta (e não uma resposta de verdade)."""
    if not texto:
        return False
    return bool(_PADRAO_CHAMADA_FALSA.search(texto))


# ============================================================
# DETECÇÃO DE RESPOSTA QUEBRADA / RACIOCÍNIO VAZADO
# ============================================================

# Às vezes o modelo devolve uma resposta degenerada — uma sequência de
# pontinhos/reticências sem conteúdo de verdade — geralmente seguida de
# um comentário em inglês tipo "the assistant response is garbled, need
# to correct..." que era pra ser um raciocínio interno dela mesma sobre
# como ARRUMAR a resposta, mas acabou vazando como se fosse a resposta
# final. Isso nunca é uma resposta válida.
_PADRAO_VAZAMENTO_RACIOCINIO = re.compile(
    r"\b(the assistant response|i need to (correct|fix)|must output|"
    r"let me (fix|correct|redo)|need to correct)\b",
    re.IGNORECASE,
)


def parece_resposta_quebrada(texto):
    """Detecta duas coisas que indicam que a resposta não é válida:
    1) o texto é majoritariamente pontinhos/reticências sem conteúdo
       (resposta degenerada);
    2) apareceu um comentário em inglês sobre "corrigir a resposta" —
       sinal de que um raciocínio interno vazou pro texto final."""
    if not texto:
        return False

    texto_limpo = texto.strip()
    if not texto_limpo:
        return False

    if _PADRAO_VAZAMENTO_RACIOCINIO.search(texto_limpo):
        return True

    # conta quantos caracteres são "." ou "…" (ignorando espaços/quebras
    # de linha) — se a maior parte do texto for só isso, é sinal de
    # resposta degenerada (aquela sequência de "...", "....", "……" etc.)
    caracteres_sem_espaco = re.sub(r"\s+", "", texto_limpo)
    if len(caracteres_sem_espaco) >= 6:
        pontinhos = len(re.findall(r"[.…]", caracteres_sem_espaco))
        if pontinhos / len(caracteres_sem_espaco) > 0.5:
            return True

    return False

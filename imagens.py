"""
Geração de imagens da Juju (estilo ChatGPT).

Ordem em que ela tenta (a primeira que funcionar é usada):
 1) LOCAL — na placa de vídeo NVIDIA do seu PC (ilimitado e grátis). Ligado
    sozinho se o PyTorch com CUDA e o 'diffusers' estiverem instalados
    (veja imagem_local.py). IMAGEM_LOCAL=0 no .env desliga.
 2) OpenAI (gpt-image-1) — se existir OPENAI_API_KEY (pago, melhor qualidade).
    OPENAI_IMAGE_MODEL (padrão gpt-image-1) e OPENAI_IMAGE_QUALITY
    (low, medium — padrão —, high) ajustam.
 3) Pollinations — com POLLINATIONS_API_KEY usa a API nova; sem chave, tenta o
    endereço antigo anônimo (hoje costuma dar erro 402).

A imagem é salva na pasta `imagens_geradas/` e servida pelo app em
/imagens/<arquivo> (protegido pela senha da Juju).
"""

import base64
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request

PASTA_SCRIPT = os.path.dirname(os.path.abspath(__file__))

# Permite guardar OPENAI_API_KEY (e as outras variáveis) num arquivo .env na
# pasta da Juju. Se a biblioteca python-dotenv não estiver instalada, segue
# normal e só usa as variáveis de ambiente do Windows.
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(PASTA_SCRIPT, ".env"))
except ImportError:
    pass
PASTA_IMAGENS = os.path.join(PASTA_SCRIPT, "imagens_geradas")
MAX_IMAGENS_GUARDADAS = 100  # as mais antigas são apagadas quando passar disso

TAMANHOS_OPENAI = {
    "quadrada": "1024x1024",
    "retrato": "1024x1536",
    "paisagem": "1536x1024",
}

TAMANHOS_POLLINATIONS = {
    "quadrada": (1024, 1024),
    "retrato": (1024, 1536),
    "paisagem": (1536, 1024),
}

# Reforço de qualidade só pro Pollinations (a OpenAI não precisa). Sem
# "professional photography": isso empurrava tudo pra um visual de foto,
# mesmo quando o pedido era desenho/ilustração.
REFORCO_POLLINATIONS = "highly detailed, sharp focus, well composed"


class ErroImagem(Exception):
    """Erro com mensagem já pronta pra mostrar pro usuário."""


def provedor_principal():
    return "openai" if os.environ.get("OPENAI_API_KEY") else "pollinations"


# ------------------------------------------------------------------
# OpenAI
# ------------------------------------------------------------------

def _gerar_openai(descricao, orientacao):
    try:
        from openai import OpenAI
    except ImportError:
        raise ErroImagem(
            "A biblioteca 'openai' não está instalada (pip install openai)."
        )

    modelo = os.environ.get("OPENAI_IMAGE_MODEL", "gpt-image-1")
    qualidade = os.environ.get("OPENAI_IMAGE_QUALITY", "medium")
    tamanho = TAMANHOS_OPENAI.get(orientacao, TAMANHOS_OPENAI["quadrada"])

    cliente = OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=120)
    resposta = cliente.images.generate(
        model=modelo, prompt=descricao, size=tamanho, quality=qualidade, n=1,
    )
    dados = resposta.data[0]
    if getattr(dados, "b64_json", None):
        return base64.b64decode(dados.b64_json), "png"
    if getattr(dados, "url", None):
        return _baixar(dados.url, tentativas=2)
    raise ErroImagem("A OpenAI respondeu sem nenhuma imagem.")


def _bloqueio_de_conteudo(erro):
    texto = str(erro).lower()
    return any(
        marca in texto
        for marca in ("moderation_blocked", "content_policy", "safety system")
    )


# ------------------------------------------------------------------
# Pollinations
# ------------------------------------------------------------------

class ErroHTTP(ErroImagem):
    def __init__(self, codigo, mensagem):
        super().__init__(mensagem)
        self.codigo = codigo


def _baixar(url, tentativas=3, espera_inicial=4, cabecalhos=None):
    """Baixa uma imagem (com tentativas para erros passageiros, como 429).
    Erros de pagamento/chave (401, 402, 403) NÃO são repetidos: não adianta.
    Devolve (bytes, ext)."""
    ultimo_erro = None
    for tentativa in range(tentativas):
        try:
            cab = {"User-Agent": "JujuAssistente/1.0 (uso pessoal)"}
            cab.update(cabecalhos or {})
            req = urllib.request.Request(url, headers=cab)
            with urllib.request.urlopen(req, timeout=120) as resp:
                tipo = (resp.headers.get("Content-Type") or "").lower()
                conteudo = resp.read()
            if not tipo.startswith("image/") or len(conteudo) < 1000:
                raise ErroImagem("o servidor não devolveu uma imagem válida")
            if "png" in tipo:
                return conteudo, "png"
            if "webp" in tipo:
                return conteudo, "webp"
            return conteudo, "jpg"
        except urllib.error.HTTPError as e:
            if e.code in (401, 402, 403):
                raise ErroHTTP(e.code, f"o servidor respondeu erro {e.code}")
            ultimo_erro = f"erro {e.code}"
        except Exception as e:  # rede, timeout, resposta inválida
            ultimo_erro = e
        if tentativa < tentativas - 1:
            time.sleep(espera_inicial * (tentativa + 1))
    raise ErroImagem(f"não consegui baixar a imagem ({ultimo_erro})")


def _gerar_pollinations(descricao, orientacao):
    largura, altura = TAMANHOS_POLLINATIONS.get(
        orientacao, TAMANHOS_POLLINATIONS["quadrada"]
    )
    prompt = urllib.parse.quote(f"{descricao}, {REFORCO_POLLINATIONS}")
    chave = os.environ.get("POLLINATIONS_API_KEY", "").strip()
    seed = random.randint(1, 999_999)

    if chave:
        # API atual (precisa de chave sk_..., criada em enter.pollinations.ai)
        url = (
            f"https://gen.pollinations.ai/image/{prompt}"
            f"?width={largura}&height={altura}&seed={seed}"
        )
        modelo = os.environ.get("POLLINATIONS_IMAGE_MODEL", "").strip()
        if modelo:
            url += f"&model={urllib.parse.quote(modelo, safe='')}"
        try:
            return _baixar(url, cabecalhos={"Authorization": f"Bearer {chave}"})
        except ErroHTTP as e:
            if e.codigo == 402:
                raise ErroImagem(
                    "o saldo da sua chave do Pollinations acabou (erro 402). "
                    "Veja o saldo em enter.pollinations.ai"
                )
            raise ErroImagem(
                f"o Pollinations recusou a chave (erro {e.codigo}). "
                f"Confira a POLLINATIONS_API_KEY no .env"
            )

    # Sem chave: endereço antigo e anônimo (hoje costuma dar erro 402)
    url = (
        f"https://image.pollinations.ai/prompt/{prompt}"
        f"?width={largura}&height={altura}&nologo=true&seed={seed}"
        f"&model=flux&enhance=true"
    )
    try:
        return _baixar(url)
    except ErroHTTP as e:
        if e.codigo == 402:
            raise ErroImagem(
                "o Pollinations sem chave passou a cobrar (erro 402): o limite "
                "gratuito anônimo acabou. Pra resolver: crie uma chave em "
                "enter.pollinations.ai e coloque POLLINATIONS_API_KEY no .env, "
                "ou use uma chave da OpenAI (OPENAI_API_KEY)"
            )
        raise ErroImagem(f"o Pollinations recusou o pedido (erro {e.codigo})")


# ------------------------------------------------------------------
# Salvar / limpar
# ------------------------------------------------------------------

def _salvar(conteudo, extensao):
    os.makedirs(PASTA_IMAGENS, exist_ok=True)
    nome = f"img_{time.strftime('%Y%m%d_%H%M%S')}_{random.randint(1000, 9999)}.{extensao}"
    with open(os.path.join(PASTA_IMAGENS, nome), "wb") as f:
        f.write(conteudo)
    _limpar_antigas()
    return nome


def _limpar_antigas():
    try:
        arquivos = [
            os.path.join(PASTA_IMAGENS, n) for n in os.listdir(PASTA_IMAGENS)
            if n.startswith("img_")
        ]
        if len(arquivos) <= MAX_IMAGENS_GUARDADAS:
            return
        arquivos.sort(key=os.path.getmtime)
        for caminho in arquivos[: len(arquivos) - MAX_IMAGENS_GUARDADAS]:
            os.remove(caminho)
    except OSError:
        pass


def caminho_da_imagem(nome):
    """Caminho completo de uma imagem salva (só o nome, sem pastas)."""
    return os.path.join(PASTA_IMAGENS, os.path.basename(nome))


# ------------------------------------------------------------------
# API principal
# ------------------------------------------------------------------

def gerar(descricao, orientacao="quadrada"):
    """Gera a imagem e devolve (nome_do_arquivo, provedor_usado).
    Levanta ErroImagem com mensagem amigável se não der."""
    descricao = (descricao or "").strip()
    if not descricao:
        raise ErroImagem("faltou a descrição da imagem.")

    import modo
    if modo.PUBLICO and not modo.ligado("JUJU_IMAGENS_PUBLICO"):
        raise ErroImagem("a geração de imagens está desligada neste site.")

    motivos = []

    # 1) Placa de vídeo local (ilimitado, grátis)
    try:
        import imagem_local
        if imagem_local.disponivel():
            try:
                conteudo, ext = imagem_local.gerar_local(descricao, orientacao)
                return _salvar(conteudo, ext), "local"
            except Exception as e:
                print(f"[imagens] geração local falhou: {e}")
                motivos.append(f"a geração local falhou ({str(e)[:120]})")
    except ImportError:
        pass

    # 2) OpenAI
    if os.environ.get("OPENAI_API_KEY"):
        try:
            conteudo, ext = _gerar_openai(descricao, orientacao)
            return _salvar(conteudo, ext), "openai"
        except Exception as e:
            if _bloqueio_de_conteudo(e):
                print(f"[imagens] OpenAI bloqueou por política: {e}")
                raise ErroImagem(
                    "a OpenAI recusou esse pedido por causa da política de "
                    "conteúdo. Dá pra tentar descrever de outro jeito."
                )
            print(f"[imagens] OpenAI falhou: {e}")
            motivos.append(_resumo_erro_openai(e))

    # 3) Pollinations
    try:
        conteudo, ext = _gerar_pollinations(descricao, orientacao)
        return _salvar(conteudo, ext), "pollinations"
    except ErroImagem as e:
        print(f"[imagens] Pollinations falhou: {e}")
        motivos.append(str(e))

    raise ErroImagem("; e ".join(motivos))


def _resumo_erro_openai(e):
    texto = str(e).lower()
    if "insufficient_quota" in texto or "billing" in texto or "quota" in texto:
        return "a OpenAI está sem saldo/crédito na sua conta"
    if "invalid_api_key" in texto or "incorrect api key" in texto or "401" in texto:
        return "a OpenAI recusou a chave (OPENAI_API_KEY inválida)"
    if "model" in texto and ("not found" in texto or "does not exist" in texto or "access" in texto):
        return "a conta da OpenAI não tem acesso ao modelo de imagem (talvez precise verificar a organização)"
    return f"a OpenAI falhou ({str(e)[:120]})"

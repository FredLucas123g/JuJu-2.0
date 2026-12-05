"""
Modulo de arquivos da Juju.

Permite anexar arquivos as mensagens - fotos, documentos, planilhas, audio
e video - e prepara cada tipo do jeito certo antes de mandar pra IA:

- Fotos: viram imagem de verdade (ela "ve" usando um modelo com visao).
  Inclui HEIC/HEIF (padrao do iPhone), TIFF, alem dos formatos comuns.
- Documentos (PDF, Word, txt): tem o texto extraido e entram como contexto.
- Planilhas (Excel .xlsx/.xls, CSV): as celulas viram uma tabela em texto.
- Audio: e transcrito (fala vira texto) usando o Whisper da propria Groq.
- Video: tem o audio extraido e transcrito, e um frame (quadro) do video
  vira uma "foto" pra ela analisar - ela nao assiste ao video de verdade
  (nenhum modelo de texto faz isso), mas consegue ouvir a fala e ver um
  instante dele, o que cobre a maioria dos casos de uso reais.

Usado tanto pela versao terminal (juju.py) quanto pela grafica (juju_gui.py).

IMPORTANTE: processar video (e extrair audio dele) depende do `ffmpeg`
estar instalado no sistema e acessivel no PATH - veja o README. Fotos HEIC
dependem da biblioteca opcional `pillow-heif` - sem ela, arquivos .heic
simplesmente nao sao aceitos (mensagem clara explicando o que instalar).
"""

import os
import base64
import mimetypes
import subprocess
import tempfile

EXTENSOES_IMAGEM = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp",
    ".tiff", ".tif", ".heic", ".heif",
}
EXTENSOES_DOCUMENTO_TEXTO = {".txt", ".md", ".csv", ".json", ".log"}
EXTENSOES_PDF = {".pdf"}
EXTENSOES_WORD = {".docx"}
EXTENSOES_EXCEL = {".xlsx", ".xls", ".xlsm"}
EXTENSOES_AUDIO = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".webm", ".mpeg", ".mpga"}
EXTENSOES_VIDEO = {".mp4", ".mov", ".mkv", ".avi"}

# HEIC/HEIF (fotos de iPhone) não são suportados nativamente pelo Pillow —
# precisa desse plugin opcional. Registra o "abridor" uma vez, se disponível.
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    _HEIC_DISPONIVEL = True
except ImportError:
    _HEIC_DISPONIVEL = False

MODELO_VISAO = "qwen/qwen3.6-27b"
MODELO_TRANSCRICAO = "whisper-large-v3-turbo"

# o modelo padrão (openai/gpt-oss-120b) tem só 8.000 tokens/minuto de graça
# na Groq — um documento grande junto com o prompt de sistema estoura isso
# fácil. Pra anexos de texto grandes, usamos um modelo com mais margem de
# tokens/minuto no plano gratuito.
MODELO_DOCUMENTO_GRANDE = "llama-3.3-70b-versatile"
LIMIAR_DOCUMENTO_GRANDE = 1500  # caracteres

TAMANHO_MAXIMO_TEXTO = 6000


def _limitar_texto(texto):
    if texto and len(texto) > TAMANHO_MAXIMO_TEXTO:
        return texto[:TAMANHO_MAXIMO_TEXTO] + "\n\n[...conteudo cortado, arquivo muito grande...]"
    return texto


def _extrair_texto_pdf(caminho):
    try:
        from pypdf import PdfReader
    except ImportError:
        return None, "A biblioteca 'pypdf' nao esta instalada (pip install pypdf)."
    try:
        leitor = PdfReader(caminho)
        partes = [pagina.extract_text() or "" for pagina in leitor.pages]
        texto = "\n".join(partes).strip()
        if not texto:
            return None, "Esse PDF nao tem texto extraivel (pode ser um PDF escaneado/imagem)."
        return _limitar_texto(texto), None
    except Exception as e:
        return None, f"Nao consegui ler esse PDF ({e})."


def _extrair_texto_docx(caminho):
    try:
        import docx
    except ImportError:
        return None, "A biblioteca 'python-docx' nao esta instalada (pip install python-docx)."
    try:
        documento = docx.Document(caminho)
        texto = "\n".join(p.text for p in documento.paragraphs).strip()
        return _limitar_texto(texto), None
    except Exception as e:
        return None, f"Nao consegui ler esse documento Word ({e})."


MAX_LINHAS_POR_PLANILHA = 200  # evita estourar o limite de tokens numa planilha gigante


def _extrair_texto_xlsx(caminho):
    """Le uma planilha Excel e transforma as celulas numa tabela em texto
    simples (uma aba por vez, valores separados por ' | '), pra IA
    conseguir 'ler' os dados como se fossem uma tabela normal."""
    try:
        from openpyxl import load_workbook
    except ImportError:
        return None, "A biblioteca 'openpyxl' nao esta instalada (pip install openpyxl)."
    try:
        pasta_de_trabalho = load_workbook(caminho, read_only=True, data_only=True)
    except Exception as e:
        return None, f"Nao consegui abrir essa planilha ({e})."

    partes = []
    try:
        for nome_aba in pasta_de_trabalho.sheetnames:
            aba = pasta_de_trabalho[nome_aba]
            partes.append(f"## Aba: {nome_aba}")
            linhas_lidas = 0
            for linha in aba.iter_rows(values_only=True):
                if linhas_lidas >= MAX_LINHAS_POR_PLANILHA:
                    partes.append("[...mais linhas nessa aba, cortadas por tamanho...]")
                    break
                valores = ["" if v is None else str(v) for v in linha]
                if any(v.strip() for v in valores):  # pula linhas totalmente vazias
                    partes.append(" | ".join(valores))
                    linhas_lidas += 1
    finally:
        pasta_de_trabalho.close()

    texto = "\n".join(partes).strip()
    if not texto:
        return None, "Essa planilha parece estar vazia."
    return _limitar_texto(texto), None


def _ler_texto_simples(caminho):
    try:
        with open(caminho, "r", encoding="utf-8", errors="replace") as f:
            return _limitar_texto(f.read()), None
    except OSError as e:
        return None, f"Nao consegui abrir esse arquivo ({e})."


MAIOR_LADO_MAXIMO = 640  # pixels — imagens maiores custam muitos tokens de visão
LIMIAR_BYTES_SEGUNDA_PASSADA = 110_000  # ~110KB: acima disso, comprime mais


def _redimensionar(imagem, maior_lado_alvo):
    largura, altura = imagem.size
    maior_lado = max(largura, altura)
    if maior_lado <= maior_lado_alvo:
        return imagem
    fator = maior_lado_alvo / maior_lado
    return imagem.resize(
        (max(1, int(largura * fator)), max(1, int(altura * fator))),
        Image.LANCZOS,
    )


def _codificar_imagem(caminho):
    """Codifica a imagem em base64 pra mandar pro modelo com visão. Antes
    disso, redimensiona (se for grande) e recomprime como JPEG — uma foto
    de celular ou uma imagem bem detalhada sem tratamento pode sozinha
    estourar o limite de tokens/minuto do plano gratuito, então vale a
    pena reduzir o peso antes de mandar. Se mesmo assim o arquivo ainda
    ficar pesado (imagens muito detalhadas comprimem pior), faz uma
    segunda passada mais agressiva antes de desistir."""
    try:
        from PIL import Image
        import io

        imagem = Image.open(caminho)
        if imagem.mode not in ("RGB", "L"):
            imagem = imagem.convert("RGB")

        imagem = _redimensionar(imagem, MAIOR_LADO_MAXIMO)

        buffer = io.BytesIO()
        imagem.save(buffer, format="JPEG", quality=72)
        bytes_imagem = buffer.getvalue()

        # imagem muito detalhada (ex: ilustração cheia de traços/textura)
        # pode continuar pesada mesmo redimensionada — comprime em passadas
        # progressivamente mais agressivas até caber num tamanho razoável
        passadas_extras = [(384, 55), (288, 45)]
        for lado_alvo, qualidade in passadas_extras:
            if len(bytes_imagem) <= LIMIAR_BYTES_SEGUNDA_PASSADA:
                break
            imagem_menor = _redimensionar(imagem, lado_alvo)
            buffer_extra = io.BytesIO()
            imagem_menor.save(buffer_extra, format="JPEG", quality=qualidade)
            bytes_imagem = buffer_extra.getvalue()

        dados = base64.b64encode(bytes_imagem).decode("utf-8")
        return dados, "image/jpeg"
    except ImportError:
        # Pillow nao instalado - manda a imagem original, sem redimensionar
        # (funciona, mas corre mais risco de estourar o limite de tokens)
        return _codificar_imagem_sem_redimensionar(caminho)
    except Exception:
        return _codificar_imagem_sem_redimensionar(caminho)


def _codificar_imagem_sem_redimensionar(caminho):
    mime, _ = mimetypes.guess_type(caminho)
    mime = mime or "image/png"
    with open(caminho, "rb") as f:
        dados = base64.b64encode(f.read()).decode("utf-8")
    return dados, mime


def _transcrever_audio(cliente_groq, caminho):
    try:
        tamanho = os.path.getsize(caminho)
        print(f"[audio] transcrevendo {os.path.basename(caminho)} ({tamanho} bytes)", flush=True)
        with open(caminho, "rb") as f:
            resposta = cliente_groq.audio.transcriptions.create(
                file=(os.path.basename(caminho), f.read()),
                model=MODELO_TRANSCRICAO,
                language="pt",
            )
        texto = (resposta.text or "").strip()
        if not texto:
            print("[audio] transcrição veio vazia (nenhuma fala identificada)", flush=True)
            return None, "Nao identifiquei fala nesse audio."
        print(f"[audio] transcrição OK ({len(texto)} caracteres): {texto[:120]!r}", flush=True)
        return _limitar_texto(texto), None
    except Exception as e:
        print(f"[audio] ERRO ao transcrever: {e!r}", flush=True)
        return None, f"Nao consegui transcrever esse audio ({e})."


def _ffmpeg_disponivel():
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        return True
    except (FileNotFoundError, subprocess.CalledProcessError):
        return False


def _extrair_audio_de_video(caminho_video):
    caminho_audio = tempfile.mktemp(suffix=".wav")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", caminho_video, "-vn", "-ar", "16000", "-ac", "1", caminho_audio],
            check=True, capture_output=True,
        )
        return caminho_audio, None
    except subprocess.CalledProcessError as e:
        return None, f"Nao consegui extrair o audio do video ({e})."


def _extrair_frame_de_video(caminho_video, segundo=1):
    caminho_frame = tempfile.mktemp(suffix=".jpg")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(segundo), "-i", caminho_video, "-frames:v", "1", caminho_frame],
            check=True, capture_output=True,
        )
        return caminho_frame, None
    except subprocess.CalledProcessError as e:
        return None, f"Nao consegui tirar um frame do video ({e})."


def preparar_anexo(caminho, cliente_groq):
    if not caminho or not os.path.exists(caminho):
        return {"tipo": "erro", "mensagem": f"Nao encontrei o arquivo '{caminho}'."}

    nome = os.path.basename(caminho)
    extensao = os.path.splitext(caminho)[1].lower()

    if extensao in (".heic", ".heif") and not _HEIC_DISPONIVEL:
        return {
            "tipo": "erro",
            "mensagem": (
                "Fotos em formato HEIC/HEIF (padrão do iPhone) precisam da "
                "biblioteca opcional 'pillow-heif', que não está instalada "
                "(pip install pillow-heif). Outra opção rápida: exporte a "
                "foto como JPG/PNG antes de anexar."
            ),
        }

    if extensao in EXTENSOES_IMAGEM:
        dados, mime = _codificar_imagem(caminho)
        return {"tipo": "imagem", "base64": dados, "mime": mime, "nome": nome}

    if extensao in EXTENSOES_PDF:
        texto, erro = _extrair_texto_pdf(caminho)
        if erro:
            return {"tipo": "erro", "mensagem": erro}
        return {"tipo": "texto", "conteudo": texto, "nome": nome, "categoria": "PDF"}

    if extensao in EXTENSOES_WORD:
        texto, erro = _extrair_texto_docx(caminho)
        if erro:
            return {"tipo": "erro", "mensagem": erro}
        return {"tipo": "texto", "conteudo": texto, "nome": nome, "categoria": "documento Word"}

    if extensao in EXTENSOES_EXCEL:
        texto, erro = _extrair_texto_xlsx(caminho)
        if erro:
            return {"tipo": "erro", "mensagem": erro}
        return {"tipo": "texto", "conteudo": texto, "nome": nome, "categoria": "planilha Excel"}

    if extensao in EXTENSOES_DOCUMENTO_TEXTO:
        texto, erro = _ler_texto_simples(caminho)
        if erro:
            return {"tipo": "erro", "mensagem": erro}
        return {"tipo": "texto", "conteudo": texto, "nome": nome, "categoria": "arquivo de texto"}

    if extensao in EXTENSOES_AUDIO:
        texto, erro = _transcrever_audio(cliente_groq, caminho)
        if erro:
            return {"tipo": "erro", "mensagem": erro}
        return {"tipo": "texto", "conteudo": texto, "nome": nome, "categoria": "audio transcrito"}

    if extensao in EXTENSOES_VIDEO:
        if not _ffmpeg_disponivel():
            return {
                "tipo": "erro",
                "mensagem": (
                    "Processar video precisa do ffmpeg instalado no seu "
                    "sistema (e no PATH), e nao encontrei ele. Veja o "
                    "README pra instalar."
                ),
            }

        transcricao = None
        caminho_audio, erro_audio = _extrair_audio_de_video(caminho)
        if not erro_audio:
            transcricao, _ = _transcrever_audio(cliente_groq, caminho_audio)
            try:
                os.remove(caminho_audio)
            except OSError:
                pass

        caminho_frame, erro_frame = _extrair_frame_de_video(caminho)
        if erro_frame:
            if transcricao:
                return {
                    "tipo": "texto",
                    "conteudo": transcricao,
                    "nome": nome,
                    "categoria": "video (so consegui o audio, nao um frame)",
                }
            return {"tipo": "erro", "mensagem": erro_frame}

        dados, mime = _codificar_imagem(caminho_frame)
        try:
            os.remove(caminho_frame)
        except OSError:
            pass
        return {
            "tipo": "video",
            "base64": dados,
            "mime": mime,
            "nome": nome,
            "transcricao": transcricao,
        }

    return {
        "tipo": "erro",
        "mensagem": (
            f"Ainda nao sei processar arquivos '{extensao}'. Fotos (incluindo "
            f"HEIC/TIFF), PDF, Word, Excel, txt, audio e video ja funcionam."
        ),
    }


def montar_mensagem_com_anexo(mensagem_usuario, anexo):
    """Monta o 'content' da mensagem do usuario pra API, a partir do
    anexo ja processado. Devolve (conteudo, modelo_sugerido), onde
    modelo_sugerido e None (usa o modelo padrao normalmente) ou o nome de
    um modelo que deve ser usado so nessa chamada (visao, ou um modelo com
    mais folga de tokens/minuto pra documentos grandes)."""
    if anexo["tipo"] == "texto":
        if anexo.get("categoria") == "audio transcrito":
            # trata a fala transcrita exatamente como se o usuário tivesse
            # digitado ela — sem envolver com "[Arquivo anexado: ... áudio
            # ...]", que faz a IA reagir à palavra "áudio" com a recusa
            # padrão de "não consigo ouvir arquivos de áudio", mesmo já
            # tendo o texto certinho na mão. Aqui a transcrição JÁ é o
            # texto, não uma referência a um arquivo separado.
            texto_final = (
                f"{mensagem_usuario}\n\n{anexo['conteudo']}"
                if mensagem_usuario
                else anexo["conteudo"]
            )
            return texto_final, None

        aviso = f"[Arquivo anexado: {anexo['nome']} ({anexo['categoria']})]\n{anexo['conteudo']}"
        texto_final = f"{mensagem_usuario}\n\n{aviso}" if mensagem_usuario else aviso
        modelo_sugerido = (
            MODELO_DOCUMENTO_GRANDE if len(anexo["conteudo"]) > LIMIAR_DOCUMENTO_GRANDE else None
        )
        return texto_final, modelo_sugerido

    if anexo["tipo"] == "imagem":
        texto_usuario = mensagem_usuario or "O que voce ve nessa imagem?"
        conteudo = [
            {"type": "text", "text": texto_usuario},
            {"type": "image_url", "image_url": {"url": f"data:{anexo['mime']};base64,{anexo['base64']}"}},
        ]
        return conteudo, MODELO_VISAO

    if anexo["tipo"] == "video":
        texto_usuario = mensagem_usuario or "O que esta acontecendo nesse video?"
        if anexo.get("transcricao"):
            texto_usuario += (
                f"\n\n[Transcricao do audio do video:]\n{anexo['transcricao']}\n"
                f"[A imagem anexada e um unico frame/quadro retirado do "
                f"video, nao o video inteiro - deixe isso claro se for "
                f"relevante pra resposta.]"
            )
        conteudo = [
            {"type": "text", "text": texto_usuario},
            {"type": "image_url", "image_url": {"url": f"data:{anexo['mime']};base64,{anexo['base64']}"}},
        ]
        return conteudo, MODELO_VISAO

    return mensagem_usuario, None


def registrar_e_montar_contexto(historico, mensagens_sistema, mensagem_usuario, anexo, max_contexto):
    """Adiciona a mensagem do usuario ao historico PERSISTENTE (numa versao
    leve, sem o base64 pesado de imagem/video) e devolve o `contexto` de
    verdade que vai pra API nessa chamada (que pode incluir a imagem
    pesada, so nessa chamada - sem inchar o arquivo de memoria salvo em
    disco nem gastar tokens repetindo a imagem em conversas futuras).

    Devolve (contexto, modelo_sugerido) — modelo_sugerido e None (usa o
    modelo padrao) ou o nome de um modelo alternativo pra usar so nessa
    chamada (visao, ou mais folga de tokens/minuto pra documento grande).
    """
    if anexo and anexo.get("tipo") in ("imagem", "video"):
        conteudo_pesado, modelo_sugerido = montar_mensagem_com_anexo(mensagem_usuario, anexo)
        nome_arquivo = anexo.get("nome", "arquivo")
        if anexo["tipo"] == "imagem":
            conteudo_leve = f"[imagem anexada: {nome_arquivo}] {mensagem_usuario}".strip()
        else:
            trecho = anexo.get("transcricao")
            sufixo = f" (audio transcrito: {trecho[:300]})" if trecho else ""
            conteudo_leve = f"[video anexado: {nome_arquivo}]{sufixo} {mensagem_usuario}".strip()

        historico.append({"role": "user", "content": conteudo_leve})
        contexto = (
            mensagens_sistema
            + historico[-max_contexto:-1]
            + [{"role": "user", "content": conteudo_pesado}]
        )
        return contexto, modelo_sugerido

    if anexo and anexo.get("tipo") == "texto":
        conteudo_final, modelo_sugerido = montar_mensagem_com_anexo(mensagem_usuario, anexo)
        historico.append({"role": "user", "content": conteudo_final})
        contexto = mensagens_sistema + historico[-max_contexto:]
        return contexto, modelo_sugerido

    historico.append({"role": "user", "content": mensagem_usuario})
    contexto = mensagens_sistema + historico[-max_contexto:]
    return contexto, None

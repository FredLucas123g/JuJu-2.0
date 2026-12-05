#!/usr/bin/env python3
"""
JUJU - Versão Web

Roda um servidor local no seu PC e abre a Juju no navegador. Por trás dos
panos, usa exatamente a mesma lógica de sempre (juju.py, ferramentas.py,
memoria.py, estado.py, personalidade.py, arquivos.py) — só troca a
interface gráfica (antes tkinter, agora HTML/JS no navegador).

Como usar:
    1. Instale as dependências:  pip install -r requirements.txt
    2. Configure a variável GROQ_API_KEY (veja README.md)
    3. Rode:  python app.py
       (ou dê duplo clique em abrir_juju_web.bat)
"""

import base64
import hashlib
import secrets
import os
import sys
import subprocess
import tempfile
import threading
import time
import webbrowser
from datetime import timedelta

try:
    from flask import (
        Flask, request, jsonify, render_template, redirect, url_for, session,
        send_file,
    )
except ImportError:
    print("❌ Biblioteca 'flask' não encontrada.")
    print("   Instale com: pip install flask")
    sys.exit(1)

from juju import Juju, NOME_USUARIO, NOME_ASSISTENTE
import arquivos
from ferramentas import extrair_imagem_calculo, extrair_imagem_gerada, PASTA_IMAGENS_CALCULO
import imagens
import imagem_local
import modo
import visitante
import limites
import armazenamento_nuvem as nuvem
from contextlib import nullcontext
from werkzeug.middleware.proxy_fix import ProxyFix

# No Render (e na maioria dos serviços de hospedagem), a porta certa pra
# escutar vem numa variável de ambiente chamada PORT — cada hospedagem
# escolhe a porta, não dá pra fixar 5000. Local no seu PC essa variável
# não existe, então cai no 5000 de sempre.
PORTA = int(os.environ.get("PORT", 5000))

# O Render define essa variável sozinho em todo serviço hospedado lá —
# usamos ela pra saber se estamos rodando hospedado ou local no seu PC, e
# não tentar abrir um navegador dentro do servidor (que nem tem tela)
# quando estiver hospedado.
RODANDO_HOSPEDADO = bool(os.environ.get("RENDER"))

app = Flask(__name__)

# Chave usada pelo Flask pra assinar o cookie de sessão (o que mantém você
# "logado"). Pode trocar via variável de ambiente SECRET_KEY se quiser,
# mas ter um valor fixo aqui já é suficiente pro uso pessoal — só evita
# que todo mundo tenha que logar de novo cada vez que o servidor reinicia.
_chave_sessao = os.environ.get("SECRET_KEY")
if modo.PUBLICO and not _chave_sessao:
    # site público: nunca use uma chave conhecida. Sem SECRET_KEY definida, gera
    # uma aleatória (os visitantes só "esquecem" a sessão se o servidor reiniciar).
    _chave_sessao = secrets.token_hex(32)
app.secret_key = _chave_sessao or "juju-chave-de-sessao-fixa-pessoal"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)

if modo.PUBLICO:
    # atrás do proxy da hospedagem (Render, Cloudflare...) o IP real do
    # visitante vem no cabeçalho X-Forwarded-For; JUJU_PROXIES = quantos
    # proxies existem na frente (1 no Render sozinho)
    app.wsgi_app = ProxyFix(
        app.wsgi_app, x_for=modo.numero("JUJU_PROXIES", 1), x_proto=1, x_host=1
    )
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # cookie só por HTTPS (o site público tem que usar https). Pra testar
        # em http://127.0.0.1, defina JUJU_COOKIE_INSEGURO=1
        SESSION_COOKIE_SECURE=not modo.ligado("JUJU_COOKIE_INSEGURO"),
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,   # anexos de até 6 MB
    )
    LIMITE_TEXTO_PUBLICO = 2000
    EXTENSOES_PUBLICO = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".pdf", ".txt"}

# Senha de acesso à Juju. Pra trocar, é só abrir o arquivo senha.txt (na
# mesma pasta do app.py), escrever a senha que você quiser na primeira linha
# e salvar. Se existir a variável de ambiente JUJU_SENHA (ex.: no Render),
# ela tem prioridade sobre o arquivo.
PASTA_APP = os.path.dirname(os.path.abspath(__file__))
ARQUIVO_SENHA_TXT = os.path.join(PASTA_APP, "senha.txt")
PLACEHOLDER_SENHA = "TROQUE_ESTA_SENHA"


def _ler_senha():
    env = os.environ.get("JUJU_SENHA", "").strip()
    if env:
        return env
    try:
        with open(ARQUIVO_SENHA_TXT, "r", encoding="utf-8-sig") as f:
            return f.readline().strip()
    except OSError:
        return ""


# A senha SÓ é exigida quando a Juju está hospedada na internet (Render) ou
# se você pedir de propósito com a variável de ambiente JUJU_EXIGIR_SENHA=1
# (por exemplo, se você abrir a Juju por fora com um túnel tipo cloudflared).
# Rodando normalmente no seu PC (endereço 127.0.0.1) não tem senha: só o seu
# computador consegue acessar.
EXIGIR_SENHA = (RODANDO_HOSPEDADO and not modo.PUBLICO) or os.environ.get(
    "JUJU_EXIGIR_SENHA", ""
).strip().lower() in ("1", "sim", "true", "on")

SENHA_ACESSO = _ler_senha() if EXIGIR_SENHA else ""
if EXIGIR_SENHA and (not SENHA_ACESSO or SENHA_ACESSO == PLACEHOLDER_SENHA):
    print("❌ Senha da Juju ainda não definida.")
    print("   Defina a variável JUJU_SENHA (ou escreva a senha na primeira linha")
    print("   do senha.txt), salve e abra a Juju de novo.")
    sys.exit(1)

# Token guardado no cookie de login: depende da senha, então trocar a senha
# derruba automaticamente todas as sessões que já estavam logadas.
TOKEN_SESSAO = hashlib.sha256(
    (SENHA_ACESSO + "|" + app.secret_key).encode("utf-8")
).hexdigest()

# "Quebra-cache": aumenta esse número toda vez que style.css ou script.js
# mudarem. O navegador guarda esses arquivos em cache agressivamente por
# padrão, então sem isso ele pode continuar usando uma versão antiga
# salva, mesmo depois de um deploy novo — colocando esse número na URL
# do arquivo (?v=N), o navegador entende que é um arquivo "diferente" e
# busca a versão nova sozinho, sem precisar limpar cache manualmente.
VERSAO_ESTATICO = "6"


@app.before_request
def identificar_visitante():
    """MODO PÚBLICO: dá a cada visitante um id secreto (num cookie assinado)
    e avisa o resto do programa quem ele é — é isso que mantém uma conversa
    separada da outra."""
    if not modo.PUBLICO or request.endpoint in ("static", "saude"):
        return
    vid = session.get("vid")
    if not isinstance(vid, str) or len(vid) != 32:
        vid = secrets.token_hex(16)
        session.permanent = True
        session["vid"] = vid
    visitante.definir(vid)


@app.teardown_request
def esquecer_visitante(_erro):
    visitante.limpar()


@app.after_request
def cabecalhos_de_seguranca(resposta):
    if modo.PUBLICO:
        resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
        resposta.headers.setdefault("X-Frame-Options", "DENY")
        resposta.headers.setdefault("Referrer-Policy", "no-referrer")
    return resposta


@app.errorhandler(413)
def arquivo_grande_demais(_erro):
    return jsonify({"resposta": "⚠️ Esse arquivo é grande demais (o limite é 6 MB)."}), 413


@app.route("/saude")
def saude():
    """Endereço simples pra hospedagem conferir se o site está de pé."""
    return "ok"


@app.before_request
def exigir_login():
    """Bloqueia qualquer página/rota até a pessoa entrar com a senha
    certa em /login. Só a própria página de login e os arquivos estáticos
    (CSS/JS) ficam de fora dessa trava."""
    if not EXIGIR_SENHA:
        return  # modo local: sem senha
    rotas_livres = {"login", "static", "saude"}
    if request.endpoint in rotas_livres or request.endpoint is None:
        return
    if session.get("autenticado") != TOKEN_SESSAO:
        return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if not EXIGIR_SENHA:
        return redirect(url_for("pagina_principal"))
    erro = None
    if request.method == "POST":
        senha_digitada = request.form.get("senha", "")
        if secrets.compare_digest(senha_digitada.encode("utf-8"), SENHA_ACESSO.encode("utf-8")):
            session.permanent = True
            session["autenticado"] = TOKEN_SESSAO
            return redirect(url_for("pagina_principal"))
        erro = "Senha incorreta."
    return render_template(
        "login.html", nome_assistente=NOME_ASSISTENTE, erro=erro,
        versao_estatico=VERSAO_ESTATICO,
    )


@app.route("/logout")
def logout():
    if not EXIGIR_SENHA:
        return redirect(url_for("pagina_principal"))
    session.pop("autenticado", None)
    return redirect(url_for("login"))

# Uma única instância da Juju, compartilhada entre as requisições — a
# "memória de trabalho" dela (self.historico) fica em RAM enquanto o
# servidor está de pé, e é sincronizada com o arquivo em disco a cada
# resposta (igual já acontecia nas versões terminal/gráfica).
_juju = None
_erro_inicializacao = None


_jujus = {}                       # visitante_id -> {"juju": Juju, "t": último uso}
_trava_jujus = threading.Lock()


def _podar_jujus(agora):
    for vid in [v for v, r in _jujus.items() if agora - r["t"] > nuvem.TTL_SEGUNDOS]:
        _jujus.pop(vid, None)
    while len(_jujus) > nuvem.MAX_VISITANTES:
        _jujus.pop(min(_jujus, key=lambda v: _jujus[v]["t"]), None)


def obter_juju():
    """Cria a instância da Juju na primeira vez que for necessária (não no
    import do módulo), pra dar uma mensagem de erro amigável no navegador
    se a chave de API estiver faltando, em vez de travar o servidor.

    No MODO PÚBLICO cada visitante tem a sua própria Juju (conversa, humor e
    memória separados); no modo pessoal existe uma só."""
    global _juju, _erro_inicializacao
    chave = os.environ.get("GROQ_API_KEY")

    if modo.PUBLICO:
        vid = visitante.atual()
        if not chave:
            _erro_inicializacao = "A Juju está indisponível no momento. Tente mais tarde."
            return None
        if not vid:
            return None
        agora = time.time()
        with _trava_jujus:
            _podar_jujus(agora)
            registro = _jujus.get(vid)
            if registro:
                registro["t"] = agora
                return registro["juju"]
        nova = Juju(chave)
        nova.trava = threading.Lock()  # uma mensagem por vez por visitante
        with _trava_jujus:
            registro = _jujus.setdefault(vid, {"juju": nova, "t": agora})
            registro["t"] = agora
            _podar_jujus(agora)
            return registro["juju"]

    if _juju is not None:
        return _juju
    if not chave:
        _erro_inicializacao = (
            "Variável GROQ_API_KEY não encontrada. Configure-a antes de "
            "abrir a Juju (veja o README.md)."
        )
        return None
    _juju = Juju(chave)
    return _juju


@app.route("/")
def pagina_principal():
    return render_template(
        "index.html", nome_usuario=NOME_USUARIO, nome_assistente=NOME_ASSISTENTE,
        versao_estatico=VERSAO_ESTATICO, exigir_senha=EXIGIR_SENHA,
        modo_publico=modo.PUBLICO,
    )


@app.route("/api/estado_inicial")
def estado_inicial():
    juju = obter_juju()
    if juju is None:
        return jsonify({"erro": _erro_inicializacao})
    return jsonify({
        "erro": None,
        "tem_memoria": bool(juju.historico),
        "nome_usuario": NOME_USUARIO,
        "nome_assistente": NOME_ASSISTENTE,
    })


@app.route("/api/mensagem", methods=["POST"])
def mensagem():
    juju = obter_juju()
    if juju is None:
        return jsonify({"resposta": f"⚠️ {_erro_inicializacao}"})

    texto = (request.form.get("mensagem") or "").strip()
    arquivo_enviado = request.files.get("arquivo")

    if modo.PUBLICO:
        if len(texto) > LIMITE_TEXTO_PUBLICO:
            return jsonify({"resposta": f"⚠️ Mensagem muito longa (máximo {LIMITE_TEXTO_PUBLICO} caracteres)."}), 400
        if arquivo_enviado and arquivo_enviado.filename:
            extensao = os.path.splitext(arquivo_enviado.filename)[1].lower()
            if extensao not in EXTENSOES_PUBLICO:
                return jsonify({"resposta": "⚠️ Neste site dá pra enviar imagens (jpg, png, webp, gif), PDF ou TXT."}), 400
        liberado, aviso = limites.permitir(visitante.atual(), request.remote_addr or "?")
        if not liberado:
            return jsonify({"resposta": f"⏳ {aviso}"}), 429

    anexo = None
    if arquivo_enviado and arquivo_enviado.filename:
        sufixo = os.path.splitext(arquivo_enviado.filename)[1]
        descritor, caminho_temp = tempfile.mkstemp(suffix=sufixo)
        os.close(descritor)
        try:
            arquivo_enviado.save(caminho_temp)
            anexo = arquivos.preparar_anexo(caminho_temp, juju.client)
        finally:
            try:
                os.remove(caminho_temp)
            except OSError:
                pass

        if anexo and anexo.get("tipo") == "erro":
            return jsonify({"resposta": f"⚠️ {anexo['mensagem']}"})

    if not texto and not anexo:
        return jsonify({"resposta": "⚠️ Mande uma mensagem ou anexe um arquivo."})

    try:
        with (getattr(juju, "trava", None) or nullcontext()):
            resposta = juju.responder(texto, anexo=anexo)
    except Exception as e:
        resposta = (
            "❌ Tive um problema técnico inesperado processando isso "
            f"(detalhe: {e}). Pode tentar de novo?"
        )

    # se a resposta trouxer a marca de imagem de cálculo, troca pela
    # imagem já embutida direto na resposta (base64/data URI) — antes
    # isso virava uma URL tipo "/imagem_calculo/arquivo.png" que exigia
    # uma SEGUNDA requisição do navegador pra buscar o arquivo temporário
    # no disco, e essa segunda requisição podia falhar (antivírus,
    # limpeza automática da pasta temp do Windows, timing entre
    # processos) — daí a imagem aparecer quebrada. Embutindo os bytes da
    # imagem direto na mesma resposta, não existe mais essa segunda
    # requisição pra dar errado: o navegador já recebe a imagem pronta.
    resposta, caminho_imagem = extrair_imagem_calculo(resposta)
    imagem_calculo_url = None
    if caminho_imagem and os.path.isfile(caminho_imagem):
        try:
            with open(caminho_imagem, "rb") as f:
                dados_imagem = f.read()
            b64 = base64.b64encode(dados_imagem).decode("ascii")
            imagem_calculo_url = f"data:image/png;base64,{b64}"
        except OSError:
            imagem_calculo_url = None
        finally:
            # já foi lida e embutida na resposta, não precisa mais do
            # arquivo temporário
            try:
                os.remove(caminho_imagem)
            except OSError:
                pass

    resposta, url_imagem_gerada = extrair_imagem_gerada(resposta)

    return jsonify({
        "resposta": resposta,
        "imagem_calculo": imagem_calculo_url,
        "imagem_gerada": url_imagem_gerada,
    })


@app.route("/imagens/<path:nome>")
def servir_imagem(nome):
    """Entrega uma imagem gerada pela Juju (fica atrás do login, porque
    'servir_imagem' não está na lista de rotas livres). ?baixar=1 força o
    download em vez de abrir no navegador."""
    nome = os.path.basename(nome)
    caminho = imagens.caminho_da_imagem(nome)
    if not nome.startswith("img_") or not os.path.isfile(caminho):
        return ("Imagem não encontrada.", 404)
    return send_file(
        caminho,
        as_attachment=request.args.get("baixar") == "1",
        download_name=nome,
        max_age=3600,
    )


@app.route("/api/limpar", methods=["POST"])
def limpar():
    juju = obter_juju()
    if juju is not None:
        juju.limpar_memoria()
    return jsonify({"ok": True})


def _achar_navegador_chromium():
    """Procura o executável do Chrome ou Edge nos locais mais comuns do
    Windows. Devolve o caminho encontrado, ou None se não achar nenhum."""
    candidatos = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
    ]
    for caminho in candidatos:
        if os.path.exists(caminho):
            return caminho
    return None


def _abrir_ja_em_tela_cheia(url):
    """Abre o Chrome/Edge direto com a flag --start-fullscreen — isso é
    bem mais confiável do que abrir normal e simular a tecla F11 depois
    (que dependia de timing e da janela estar em foco no momento certo).
    Se não achar Chrome/Edge instalado, cai no navegador padrão normal."""
    navegador = _achar_navegador_chromium()
    if navegador:
        try:
            subprocess.Popen([navegador, "--new-window", "--start-fullscreen", url])
            return
        except Exception:
            pass  # se falhar por qualquer motivo, cai no navegador padrão normal
    webbrowser.open(url)


def _abrir_navegador_com_atraso():
    time.sleep(1.2)
    _abrir_ja_em_tela_cheia(f"http://127.0.0.1:{PORTA}")


if __name__ == "__main__":
    if RODANDO_HOSPEDADO:
        # Hospedado: sem tela pra abrir navegador nenhum, e precisa
        # escutar em 0.0.0.0 (todas as interfaces) pra hospedagem
        # conseguir rotear o tráfego externo até aqui.
        print(f"\n🚀 Juju hospedada, escutando na porta {PORTA}...\n")
        app.run(host="0.0.0.0", port=PORTA, debug=False)
    else:
        # Local no seu PC: comportamento de sempre.
        threading.Thread(target=_abrir_navegador_com_atraso, daemon=True).start()
        if not modo.PUBLICO:
            imagem_local.pre_aquecer()  # carrega o modelo de imagens em 2º plano
        print(f"\n🚀 Juju rodando em http://127.0.0.1:{PORTA} — abrindo no navegador...\n")
        if EXIGIR_SENHA:
            print("🔒 Acesso protegido por senha.\n")
        else:
            print("🔓 Sem senha: só este computador acessa a Juju.\n")
        app.run(host="127.0.0.1", port=PORTA, debug=False)

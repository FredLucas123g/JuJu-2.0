#!/usr/bin/env python3
"""
JUJU - Assistente Pessoal (rodando no Groq, gratuito e rápido)
Com memória permanente entre sessões.

Como usar:
    1. Instale as dependências:  pip install -r requirements.txt
    2. Configure sua chave de API (veja README.md)
    3. Rode:  python juju.py
"""

import os
import re
import sys
import json
from datetime import datetime

try:
    from groq import Groq
except ImportError:
    print("❌ Biblioteca 'groq' não encontrada.")
    print("   Instale com: pip install groq")
    sys.exit(1)

import memoria
import estado
import personalidade
import vida_interior
import conhecimento
import arquivos
from ferramentas import (
    FERRAMENTAS_DISPONIVEIS,
    TODAS_DEFINICOES,
    descrever_acao,
    precisa_de_busca,
    precisa_de_imagem,
    precisa_de_calculo,
    extrair_imagem_calculo,
    MARCADOR_IMAGEM_CALCULO,
    extrair_imagem_gerada,
    MARCADOR_IMAGEM_GERADA,
    parece_chamada_de_funcao_falsa,
    parece_resposta_quebrada,
)


# ============================================================
# CONFIGURAÇÕES
# ============================================================

NOME_ASSISTENTE = "Juju"
import modo
NOME_USUARIO = "visitante" if modo.PUBLICO else (os.environ.get("USER") or os.environ.get("USERNAME") or "Chefe")
MODELO = "openai/gpt-oss-120b"  # modelo flagship da Groq: maior, com raciocínio nativo embutido

# A personalidade fixa e o estado evolutivo (vínculo, humor, fatos
# guardados por conta própria) agora vivem em personalidade.py e
# estado.py — veja esses arquivos pra ajustar quem a Juju é.

CORES = {
    "juju": "\033[96m",      # ciano
    "usuario": "\033[92m",   # verde
    "sistema": "\033[93m",   # amarelo
    "erro": "\033[91m",      # vermelho
    "reset": "\033[0m",
    "negrito": "\033[1m",
}


# ============================================================
# FUNÇÕES AUXILIARES
# ============================================================

def imprimir(texto, cor="reset"):
    print(f"{CORES[cor]}{texto}{CORES['reset']}")


def banner():
    imprimir("=" * 50, "sistema")
    imprimir(f"   {NOME_ASSISTENTE.upper()} — Assistente Pessoal (Groq)", "negrito")
    imprimir("=" * 50, "sistema")
    imprimir("Digite sua mensagem e pressione Enter.")
    imprimir(
        "Comandos: 'sair' encerra | 'limpar' apaga a memória | "
        "'anexar <caminho>' anexa um arquivo (foto/PDF/Word/áudio/vídeo) "
        "à sua próxima mensagem\n",
        "sistema",
    )


def carregar_chave_api():
    """Busca a chave de API do Groq na variável de ambiente."""
    chave = os.environ.get("GROQ_API_KEY")
    if not chave:
        imprimir("⚠️  Nenhuma chave de API encontrada na variável GROQ_API_KEY.", "erro")
        imprimir("   Veja o README.md para saber como pegar a sua (é grátis).\n", "erro")
        chave = input("Cole sua chave de API aqui (ou Enter para sair): ").strip()
        if not chave:
            sys.exit(1)
    return chave


def hora_atual():
    return datetime.now().strftime("%H:%M")


# ============================================================
# LÓGICA PRINCIPAL DA JUJU
# ============================================================

class Juju:
    def __init__(self, api_key):
        self.client = Groq(api_key=api_key)
        self.historico = memoria.carregar_historico()  # lembra de conversas antigas
        self.arquivo_pendente = None  # caminho de um arquivo anexado, aguardando a próxima mensagem

    def responder(self, mensagem_usuario, anexo=None):
        estado.registrar_interacao(mensagem_usuario or "")

        # com foto/vídeo, o modelo de visão tem um teto de tokens/minuto
        # apertado (8.000) e a imagem sozinha já consome boa parte disso —
        # usa uma personalidade mais curta e menos histórico de conversa
        # pra sobrar mais espaço pra imagem em si
        tem_imagem_ou_video = bool(anexo) and anexo.get("tipo") in ("imagem", "video")
        max_contexto = 6 if tem_imagem_ou_video else memoria.MAX_MENSAGENS_CONTEXTO
        personalidade_a_usar = (
            personalidade.montar_personalidade_compacta(NOME_USUARIO)
            if tem_imagem_ou_video
            else personalidade.montar_personalidade(NOME_USUARIO)
        )

        mensagens_sistema = [
            {"role": "system", "content": personalidade_a_usar},
            {"role": "system", "content": memoria.contexto_temporal()},
        ]
        # conhecimento extra: trechos dos arquivos da pasta `conhecimento/` e
        # lembranças de conversas antigas que tenham a ver com a pergunta
        # (pulado com foto/vídeo, pra não estourar o limite de tokens)
        if not tem_imagem_ou_video:
            mensagens_sistema.extend(
                conhecimento.montar_contexto_extra(
                    self.historico, mensagem_usuario, max_contexto
                )
            )
        contexto, modelo_sugerido = arquivos.registrar_e_montar_contexto(
            self.historico, mensagens_sistema, mensagem_usuario, anexo,
            max_contexto,
        )
        modelo_a_usar = modelo_sugerido or MODELO
        # o raciocínio nativo (reasoning_effort/include_reasoning) só existe
        # no modelo padrão — modelos alternativos (visão, ou documento
        # grande) não entendem esses parâmetros
        kwargs_raciocinio = (
            {"reasoning_effort": "low", "include_reasoning": False}
            if modelo_a_usar == MODELO else {}
        )
        # com imagem/vídeo, a ideia é ela genuinamente "olhar" e comentar —
        # nada de ferramentas de busca (peso desnecessário de tokens que
        # ajuda a estourar o limite/minuto do plano gratuito) nem resposta
        # gigante por padrão
        usa_ferramentas = modelo_sugerido != arquivos.MODELO_VISAO
        max_tokens_resposta = 500 if modelo_sugerido == arquivos.MODELO_VISAO else 1536
        # se a pergunta tem cara de precisar de informação atual, de gerar
        # uma imagem, OU de fazer uma conta, força a próxima rodada a
        # obrigatoriamente usar uma ferramenta (pula essa checagem quando
        # tem imagem/vídeo anexado — nesse caso ela deve descrever o que
        # vê, não sair pesquisando/gerando/calculando por padrão)
        deve_forcar_ferramenta = (
            (
                precisa_de_busca(mensagem_usuario)
                or precisa_de_imagem(mensagem_usuario)
                or precisa_de_calculo(mensagem_usuario)
            )
            if usa_ferramentas else False
        )
        forcar_proxima_rodada = deve_forcar_ferramenta
        tentativas_correcao = 0
        # captura o caminho da imagem de cálculo direto do resultado da
        # ferramenta (código, não a IA) — assim não depende dela lembrar
        # de copiar a marca [IMAGEM_CALCULO:...] na resposta final
        imagem_calculo_capturada = None
        imagem_gerada_capturada = None

        try:
            # até 4 rodadas: dá pra ela pesquisar mais de uma vez se precisar
            for indice_rodada in range(4):
                escolha_ferramenta = "required" if forcar_proxima_rodada else "auto"
                forcar_proxima_rodada = False  # só força de novo se algo pedir explicitamente
                kwargs_chamada = {
                    "model": modelo_a_usar,
                    "messages": contexto,
                    "max_completion_tokens": max_tokens_resposta,
                    **kwargs_raciocinio,
                }
                if usa_ferramentas:
                    kwargs_chamada["tools"] = TODAS_DEFINICOES
                    kwargs_chamada["tool_choice"] = escolha_ferramenta
                try:
                    resposta = self.client.chat.completions.create(**kwargs_chamada)
                except Exception as e:
                    # às vezes a IA "erra a mão" formatando o pedido de busca — é um
                    # problema pontual de formatação, não falta de acesso à internet.
                    # Tenta de novo com a busca ainda disponível, antes de desistir.
                    if usa_ferramentas and (
                        "tool_use_failed" in str(e) or "Failed to call a function" in str(e)
                    ):
                        imprimir("⚠️ Falha ao formatar uma busca, tentando de novo...", "sistema")
                        try:
                            resposta = self.client.chat.completions.create(
                                model=modelo_a_usar,
                                messages=contexto,
                                tools=TODAS_DEFINICOES,
                                tool_choice="auto",
                                max_completion_tokens=max_tokens_resposta,
                                **kwargs_raciocinio,
                            )
                        except Exception:
                            # a ferramenta de busca falhou de novo — em vez de deixar
                            # a IA "fingir" que pesquisou (ela pode inventar uma
                            # narração falsa se você tirar a ferramenta dela), a gente
                            # é honesto com o usuário sobre a falha técnica.
                            self.historico.pop()
                            return (
                                "❌ Tive um problema técnico tentando pesquisar isso "
                                "agora (a ferramenta de busca falhou duas vezes). "
                                "Pode tentar perguntar de novo?"
                            )
                    else:
                        raise

                mensagem = resposta.choices[0].message

                if not mensagem.tool_calls:
                    texto_resposta = personalidade.separar_raciocinio(mensagem.content or "")

                    # a IA às vezes "desenha" uma chamada de função como texto
                    # comum, em vez de usar o mecanismo de verdade — ou devolve
                    # uma resposta degenerada (sequência de pontinhos) com um
                    # comentário de raciocínio interno vazado. Nenhum dos dois
                    # é uma resposta válida — detecta e força ela a se corrigir.
                    resposta_invalida = (
                        parece_chamada_de_funcao_falsa(texto_resposta)
                        or parece_resposta_quebrada(texto_resposta)
                    )
                    if resposta_invalida:
                        if tentativas_correcao < 2:
                            tentativas_correcao += 1
                            forcar_proxima_rodada = True
                            imprimir("⚠️ Resposta veio quebrada/inválida, corrigindo...", "sistema")
                            contexto.append({
                                "role": "system",
                                "content": (
                                    "Sua última resposta veio inválida — ou era uma "
                                    "tentativa de chamar uma ferramenta escrita como "
                                    "texto comum, ou veio quebrada/com raciocínio "
                                    "interno vazado dentro do texto final (nunca "
                                    "inclua comentários tipo 'preciso corrigir isso' "
                                    "na resposta visível — isso é raciocínio interno, "
                                    "não resposta). Responda de novo, só com a "
                                    "resposta final de verdade em português, direto "
                                    "ao ponto, sem nenhum comentário sobre o processo."
                                ),
                            })
                            continue
                        else:
                            # tentou corrigir e não conseguiu — melhor ser honesto do
                            # que devolver esse texto quebrado pro usuário
                            self.historico.pop()
                            return (
                                "❌ Tive dificuldade técnica repetida tentando "
                                "pesquisar isso. Pode tentar reformular a pergunta?"
                            )

                    # se uma imagem de cálculo foi gerada nessa rodada e a IA
                    # não incluiu a marca na resposta final (acontece às
                    # vezes), a gente garante isso por código, sem depender
                    # dela lembrar
                    if imagem_calculo_capturada:
                        _, ja_tem_marca = extrair_imagem_calculo(texto_resposta)
                        if not ja_tem_marca:
                            texto_resposta = (
                                texto_resposta.rstrip()
                                + "\n\n"
                                + MARCADOR_IMAGEM_CALCULO.format(caminho=imagem_calculo_capturada)
                            )

                    # mesma ideia pra imagem gerada (Pollinations) — só que
                    # aqui tem cuidados a mais: às vezes o modelo tenta
                    # "ajudar" reescrevendo a URL por conta própria (e erra
                    # caracteres no meio), ou a resposta é cortada pelo
                    # limite de tokens bem no meio da marca (ex: termina em
                    # "[IMAGEM_GERADA:" sem fechar). Em qualquer um desses
                    # casos, removemos QUALQUER tentativa (completa,
                    # incompleta, ou link solto) e colocamos, por código,
                    # só a marca certa — nunca dependendo do que a IA
                    # conseguiu (ou não) terminar de escrever.
                    if imagem_gerada_capturada:
                        texto_resposta = re.sub(r"https?://\S+", "", texto_resposta)
                        texto_resposta = re.sub(
                            r"\[IMAGEM_GERADA:.*", "", texto_resposta, flags=re.DOTALL
                        ).strip()
                        texto_resposta = (
                            texto_resposta.rstrip()
                            + "\n\n"
                            + MARCADOR_IMAGEM_GERADA.format(url=imagem_gerada_capturada)
                        )

                    self.historico.append({"role": "assistant", "content": texto_resposta})
                    memoria.salvar_historico(self.historico)
                    # a cada algumas mensagens ela reflete sozinha, em segundo
                    # plano, e atualiza a vida interior (não atrasa a resposta)
                    vida_interior.refletir_se_hora(
                        self.client, self.historico, MODELO, NOME_USUARIO,
                        kwargs_extra={"reasoning_effort": "low", "include_reasoning": False},
                    )
                    return texto_resposta

                # a IA pediu pra usar uma ferramenta — executa e devolve o resultado
                contexto.append({
                    "role": "assistant",
                    "content": mensagem.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in mensagem.tool_calls
                    ],
                })

                for tc in mensagem.tool_calls:
                    try:
                        argumentos = json.loads(tc.function.arguments)
                    except (json.JSONDecodeError, TypeError):
                        argumentos = {}
                        resultado = (
                            "Não consegui interpretar os argumentos dessa busca. "
                            "Tente reformular com uma busca mais simples e direta."
                        )
                    else:
                        imprimir(descrever_acao(tc.function.name, argumentos), "sistema")
                        funcao = FERRAMENTAS_DISPONIVEIS.get(tc.function.name)
                        if funcao:
                            try:
                                resultado = funcao(**argumentos)
                                if tc.function.name == "resolver_calculo":
                                    _, caminho_calc = extrair_imagem_calculo(resultado)
                                    if caminho_calc:
                                        imagem_calculo_capturada = caminho_calc
                                if tc.function.name == "gerar_imagem":
                                    _, url_gerada = extrair_imagem_gerada(resultado)
                                    if url_gerada:
                                        imagem_gerada_capturada = url_gerada
                            except Exception as erro_ferramenta:
                                resultado = (
                                    f"A ferramenta encontrou um erro técnico "
                                    f"({erro_ferramenta}). Tente reformular a busca "
                                    f"ou usar outra ferramenta."
                                )
                        else:
                            resultado = f"Ferramenta '{tc.function.name}' não existe."

                    contexto.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": resultado,
                    })

            # se passou de todas as rodadas sem resposta final, força uma resposta simples
            return "Desculpa, tive dificuldade pra concluir essa busca. Pode reformular a pergunta?"

        except Exception as e:
            self.historico.pop()  # remove a pergunta que não teve resposta salva
            texto_erro = str(e)
            if "401" in texto_erro or "invalid_api_key" in texto_erro:
                return "❌ Chave de API inválida. Verifique a variável GROQ_API_KEY."
            if "429" in texto_erro or "rate_limit" in texto_erro:
                return (
                    "❌ Limite de uso atingido por agora. Detalhe da Groq: "
                    f"{texto_erro[:280]}"
                )
            if "connection" in texto_erro.lower() or "timeout" in texto_erro.lower():
                return "❌ Parece que a internet caiu ou está instável agora. Verifica a conexão e tenta de novo."
            return (
                "❌ Tive um problema técnico inesperado pra responder isso "
                f"(detalhe técnico: {e}). Pode tentar de novo ou reformular a pergunta?"
            )

    def limpar_memoria(self):
        self.historico = []
        self.arquivo_pendente = None
        memoria.apagar_memoria()
        estado.apagar_estado()  # zera também vínculo, humor e fatos guardados
        vida_interior.apagar()  # e a vida interior (sentimentos, opiniões, diário)


# ============================================================
# LOOP DO CHAT
# ============================================================

def main():
    banner()
    chave = carregar_chave_api()
    juju = Juju(chave)

    if juju.historico:
        imprimir(
            f"[{hora_atual()}] {NOME_ASSISTENTE}: Que bom te ver de novo, {NOME_USUARIO}! "
            f"Ainda lembro da nossa última conversa. Como posso ajudar?\n",
            "juju",
        )
    else:
        imprimir(f"[{hora_atual()}] {NOME_ASSISTENTE}: Olá, {NOME_USUARIO}! Como posso ajudar hoje?\n", "juju")

    while True:
        try:
            entrada = input(f"{CORES['usuario']}Você: {CORES['reset']}").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            imprimir(f"\n{NOME_ASSISTENTE}: Até logo, {NOME_USUARIO}! 👋", "juju")
            break

        if not entrada:
            continue

        comando = entrada.lower()

        if comando in ("sair", "exit", "quit"):
            imprimir(f"\n{NOME_ASSISTENTE}: Até logo, {NOME_USUARIO}! 👋", "juju")
            break

        if comando == "limpar":
            juju.limpar_memoria()
            imprimir(f"\n[{hora_atual()}] {NOME_ASSISTENTE}: Memória apagada. Começando do zero.\n", "sistema")
            continue

        if comando.startswith("anexar "):
            caminho = entrada[len("anexar "):].strip().strip('"')
            if not os.path.exists(caminho):
                imprimir(f"⚠️ Não encontrei o arquivo '{caminho}'.\n", "erro")
            else:
                juju.arquivo_pendente = caminho
                imprimir(
                    f"📎 '{os.path.basename(caminho)}' anexado. Digite sua "
                    f"mensagem (ou só Enter) e envie normalmente.\n",
                    "sistema",
                )
            continue

        anexo = None
        if juju.arquivo_pendente:
            imprimir(f"📎 processando '{os.path.basename(juju.arquivo_pendente)}'...", "sistema")
            anexo = arquivos.preparar_anexo(juju.arquivo_pendente, juju.client)
            juju.arquivo_pendente = None
            if anexo.get("tipo") == "erro":
                imprimir(f"⚠️ {anexo['mensagem']}\n", "erro")
                continue

        try:
            resposta = juju.responder(entrada, anexo=anexo)
        except Exception as e:
            resposta = (
                "❌ Tive um problema técnico inesperado processando isso "
                f"(detalhe: {e}). Pode tentar de novo?"
            )

        # o terminal não consegue exibir imagem — troca a marca por um
        # aviso do caminho do arquivo, pra não vazar a marca crua na tela
        resposta, caminho_imagem = extrair_imagem_calculo(resposta)
        if caminho_imagem:
            resposta = f"{resposta}\n🧮 [imagem do cálculo salva em: {caminho_imagem}]"

        resposta, url_imagem_gerada = extrair_imagem_gerada(resposta)
        if url_imagem_gerada:
            if url_imagem_gerada.startswith("/imagens/"):
                import imagens
                url_imagem_gerada = imagens.caminho_da_imagem(url_imagem_gerada)
            resposta = f"{resposta}\n🎨 [imagem gerada: {url_imagem_gerada}]"

        imprimir(f"\n[{hora_atual()}] {NOME_ASSISTENTE}: {resposta}\n", "juju")


if __name__ == "__main__":
    main()

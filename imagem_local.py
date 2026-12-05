"""
Geração de imagens LOCAL da Juju: roda no seu próprio computador, usando a
placa de vídeo NVIDIA. Sem limite, sem pagar, sem internet (depois que o
modelo foi baixado a primeira vez).

Precisa de (veja o LEIAME no final do arquivo imagens.py ou o .env.example):
  1) PyTorch com suporte a CUDA  (comando em pytorch.org/get-started/locally)
  2) pip install diffusers transformers accelerate safetensors

Variáveis opcionais (no .env):
  IMAGEM_LOCAL=auto|0          (0 desliga a geração local)
  LOCAL_IMAGE_MODEL=...        (padrão: stabilityai/sdxl-turbo)
  LOCAL_IMAGE_STEPS=4          (passos; modelos "turbo/schnell" usam 1 a 4)
  LOCAL_IMAGE_GUIDANCE=0.0     (modelos turbo/schnell usam 0; outros ~7)

Modelos testados em teoria (não por mim, sem placa de vídeo aqui):
  - stabilityai/sdxl-turbo       ~7 GB de download, bom em placa de 6-8 GB
  - black-forest-labs/FLUX.1-schnell  ~24 GB de download, qualidade bem
    melhor, mas pesado (recomendado só com 12 GB+ de VRAM e 32 GB de RAM)
"""

import io
import os
import threading

_lock = threading.Lock()
_pipe = None
_checado = False
_disponivel = False
_motivo_indisponivel = ""


class ErroLocal(Exception):
    pass


def modelo():
    return os.environ.get("LOCAL_IMAGE_MODEL", "stabilityai/sdxl-turbo").strip()


def _eh_flux():
    return "flux" in modelo().lower()


def habilitado():
    return os.environ.get("IMAGEM_LOCAL", "auto").strip().lower() not in (
        "0", "nao", "não", "off", "false", "desligado",
    )


def motivo_indisponivel():
    return _motivo_indisponivel


def disponivel():
    """True se dá pra gerar na placa de vídeo (confere uma vez só)."""
    global _checado, _disponivel, _motivo_indisponivel
    if not habilitado():
        return False
    if _checado:
        return _disponivel
    _checado = True
    try:
        import torch  # noqa: F401
        import diffusers  # noqa: F401
    except ImportError as e:
        _motivo_indisponivel = f"biblioteca '{e.name}' não instalada"
        return False
    import torch
    if not torch.cuda.is_available():
        _motivo_indisponivel = (
            "o PyTorch instalado não enxerga a placa de vídeo (instale a versão "
            "com CUDA, pelo comando de pytorch.org/get-started/locally)"
        )
        return False
    _disponivel = True
    return True


def _tamanho(orientacao):
    if _eh_flux():
        tabela = {"quadrada": (1024, 1024), "retrato": (768, 1024), "paisagem": (1024, 768)}
    else:
        tabela = {"quadrada": (512, 512), "retrato": (512, 768), "paisagem": (768, 512)}
    return tabela.get(orientacao, tabela["quadrada"])


def _carregar():
    """Carrega o modelo na placa de vídeo (1ª vez demora; baixa o modelo se
    ele ainda não estiver no computador). Chamar sempre com _lock."""
    global _pipe
    if _pipe is not None:
        return _pipe

    import torch
    from diffusers import AutoPipelineForText2Image

    nome = modelo()
    memoria_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
    if memoria_gb < 4:
        raise ErroLocal(
            f"a placa de vídeo tem pouca memória ({memoria_gb:.1f} GB; o mínimo é ~4 GB)"
        )

    print(f"[imagens] carregando o modelo local '{nome}' "
          f"(primeira vez baixa vários GB e pode levar vários minutos)...")

    if _eh_flux():
        kwargs = {"torch_dtype": torch.bfloat16}
    else:
        kwargs = {"torch_dtype": torch.float16, "variant": "fp16"}
    try:
        pipe = AutoPipelineForText2Image.from_pretrained(nome, **kwargs)
    except (ValueError, OSError):
        if "variant" not in kwargs:
            raise
        kwargs.pop("variant")  # esse modelo não tem versão fp16 separada
        pipe = AutoPipelineForText2Image.from_pretrained(nome, **kwargs)

    # placa com bastante memória: tudo nela (rápido). Senão: vai e volta
    # da RAM (mais lento, mas cabe).
    limite_gb = 24 if _eh_flux() else 8
    if memoria_gb >= limite_gb:
        pipe.to("cuda")
    else:
        pipe.enable_model_cpu_offload()
    try:
        pipe.enable_vae_slicing()
    except Exception:
        pass

    print(f"[imagens] modelo local pronto (GPU com {memoria_gb:.1f} GB).")
    _pipe = pipe
    return _pipe


def gerar_local(descricao, orientacao="quadrada"):
    """Gera a imagem na placa de vídeo. Devolve (bytes_png, 'png')."""
    import torch

    largura, altura = _tamanho(orientacao)
    passos = int(os.environ.get("LOCAL_IMAGE_STEPS", "4"))
    guia = float(os.environ.get("LOCAL_IMAGE_GUIDANCE", "0.0"))

    with _lock:  # uma imagem por vez (a placa de vídeo é uma só)
        pipe = _carregar()
        extras = {"max_sequence_length": 256} if _eh_flux() else {}
        try:
            with torch.inference_mode():
                imagem = pipe(
                    prompt=descricao,
                    num_inference_steps=passos,
                    guidance_scale=guia,
                    width=largura,
                    height=altura,
                    **extras,
                ).images[0]
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            raise ErroLocal("faltou memória na placa de vídeo pra esse tamanho")

    buffer = io.BytesIO()
    imagem.save(buffer, "PNG")
    return buffer.getvalue(), "png"


def pre_aquecer():
    """Carrega o modelo em segundo plano quando a Juju abre, pra a primeira
    imagem não ter que esperar. Não trava a abertura da Juju."""
    def tarefa():
        try:
            if not disponivel():
                if habilitado() and _motivo_indisponivel:
                    print(f"[imagens] geração local desligada: {_motivo_indisponivel}")
                return
            with _lock:
                _carregar()
        except Exception as e:
            print(f"[imagens] não consegui carregar o modelo local: {e}")

    threading.Thread(target=tarefa, daemon=True).start()

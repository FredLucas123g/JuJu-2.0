const chat = document.getElementById("chat");
const orb = document.getElementById("orb");
const iris = orb.querySelector(".iris");
const statusAvatar = document.getElementById("status-avatar");
const campoEntrada = document.getElementById("campo-entrada");
const btnEnviar = document.getElementById("btn-enviar");
const btnLimpar = document.getElementById("btn-limpar");
const btnAnexar = document.getElementById("btn-anexar");
const btnMicrofone = document.getElementById("btn-microfone");
const inputArquivo = document.getElementById("input-arquivo");
const chipAnexo = document.getElementById("chip-anexo");
const chipAnexoNome = document.getElementById("chip-anexo-nome");
const chipAnexoRemover = document.getElementById("chip-anexo-remover");

let arquivoSelecionado = null;
let nomeUsuario = "Chefe";

function adicionarBolha(texto, remetente) {
  const linha = document.createElement("div");
  linha.className = `linha ${remetente}`;
  const bolha = document.createElement("div");
  bolha.className = `bolha ${remetente}`;
  bolha.textContent = texto;
  linha.appendChild(bolha);
  chat.appendChild(linha);
  chat.scrollTop = chat.scrollHeight;
  return bolha;
}

function adicionarBolhaImagem(texto, urlImagem, remetente, imagemGerada = false) {
  const linha = document.createElement("div");
  linha.className = `linha ${remetente}`;
  const bolha = document.createElement("div");
  bolha.className = `bolha ${remetente}`;

  if (texto) {
    const legenda = document.createElement("div");
    legenda.textContent = texto;
    legenda.style.marginBottom = "6px";
    bolha.appendChild(legenda);
  }

  const img = document.createElement("img");
  img.src = urlImagem;
  img.alt = imagemGerada ? "Imagem criada pela Juju" : "Imagem do cálculo";
  img.addEventListener("load", () => { chat.scrollTop = chat.scrollHeight; });
  img.addEventListener("error", () => {
    img.replaceWith(Object.assign(document.createElement("div"), {
      textContent: "⚠️ Não consegui carregar a imagem.",
    }));
  });
  bolha.appendChild(img);

  if (imagemGerada) {
    // clicar abre em tamanho real; o botão baixa o arquivo
    img.style.cursor = "zoom-in";
    img.addEventListener("click", () => window.open(urlImagem, "_blank"));

    const acoes = document.createElement("div");
    acoes.className = "acoes-imagem";
    const baixar = document.createElement("a");
    baixar.href = urlImagem + (urlImagem.includes("?") ? "&" : "?") + "baixar=1";
    baixar.textContent = "⬇ Baixar";
    acoes.appendChild(baixar);
    bolha.appendChild(acoes);
  }

  linha.appendChild(bolha);
  chat.appendChild(linha);
  chat.scrollTop = chat.scrollHeight;
  return bolha;
}

let estaPensando = false;

function piscar() {
  orb.classList.add("piscando");
  setTimeout(() => orb.classList.remove("piscando"), 130);
}

function olharAleatorio() {
  const limiteX = 22, limiteY = 11;
  const x = (Math.random() * 2 - 1) * limiteX;
  const y = (Math.random() * 2 - 1) * limiteY;
  iris.style.transform = `translate(calc(-50% + ${x}px), calc(-50% + ${y}px))`;
}

function olharCentro() {
  iris.style.transform = "translate(-50%, -50%)";
}

function agendarPiscar() {
  // pisca com menos frequência enquanto está "pensando" (atenção focada)
  const espera = estaPensando ? 4500 + Math.random() * 3000 : 2200 + Math.random() * 3200;
  setTimeout(() => {
    piscar();
    agendarPiscar();
  }, espera);
}

function agendarOlhar() {
  const espera = estaPensando ? 900 + Math.random() * 900 : 1800 + Math.random() * 2600;
  setTimeout(() => {
    if (estaPensando) {
      olharAleatorio(); // olhar mais "inquieto" enquanto processa
    } else if (Math.random() < 0.7) {
      olharAleatorio();
    } else {
      olharCentro();
    }
    agendarOlhar();
  }, espera);
}

agendarPiscar();
agendarOlhar();

function definirPensando(pensando) {
  estaPensando = pensando;
  orb.classList.toggle("pensando", pensando);
  statusAvatar.textContent = pensando ? "processando..." : "em repouso";
  campoEntrada.disabled = pensando;
  btnEnviar.disabled = pensando;
  btnMicrofone.disabled = pensando;
}

async function carregarEstadoInicial() {
  try {
    const resp = await fetch("/api/estado_inicial");
    const dados = await resp.json();
    if (dados.erro) {
      adicionarBolha(`⚠️ ${dados.erro}`, "juju");
      return;
    }
    nomeUsuario = dados.nome_usuario || "Chefe";
    if (dados.tem_memoria) {
      adicionarBolha(
        `Que bom te ver de novo, ${nomeUsuario}! Ainda lembro da nossa última conversa. Como posso ajudar?`,
        "juju"
      );
    } else {
      adicionarBolha(`Olá, ${nomeUsuario}! Sistemas online. Como posso ajudar?`, "juju");
    }
  } catch (e) {
    adicionarBolha("⚠️ Não consegui conectar com o servidor da Juju.", "juju");
  }
}

function selecionarArquivo(arquivo) {
  arquivoSelecionado = arquivo;
  chipAnexoNome.textContent = arquivo.name;
  chipAnexo.classList.remove("escondido");
}

function limparAnexoSelecionado() {
  arquivoSelecionado = null;
  inputArquivo.value = "";
  chipAnexo.classList.add("escondido");
}

async function enviarPayload(texto, arquivo, rotuloBolhaArquivo) {
  if (!texto && !arquivo) return;

  if (texto) adicionarBolha(texto, "usuario");
  if (arquivo) adicionarBolha(rotuloBolhaArquivo || `📎 ${arquivo.name}`, "usuario");

  definirPensando(true);

  const formData = new FormData();
  formData.append("mensagem", texto || "");
  if (arquivo) formData.append("arquivo", arquivo);

  try {
    const resp = await fetch("/api/mensagem", { method: "POST", body: formData });
    const dados = await resp.json();
    if (dados.imagem_calculo) {
      adicionarBolhaImagem(dados.resposta, dados.imagem_calculo, "juju");
    } else if (dados.imagem_gerada) {
      adicionarBolhaImagem(dados.resposta, dados.imagem_gerada, "juju", true);
    } else {
      adicionarBolha(dados.resposta, "juju");
    }
  } catch (e) {
    adicionarBolha("❌ Não consegui falar com o servidor. Ele ainda está rodando?", "juju");
  } finally {
    definirPensando(false);
    campoEntrada.focus();
  }
}

async function enviarMensagem() {
  const texto = campoEntrada.value.trim();
  const arquivo = arquivoSelecionado;
  if (!texto && !arquivo) return;

  campoEntrada.value = "";
  limparAnexoSelecionado();

  await enviarPayload(texto, arquivo, arquivo ? `📎 ${arquivo.name}` : null);
}

async function enviarAudioGravado(blob, extensao) {
  const arquivoAudio = new File([blob], `gravacao.${extensao}`, { type: blob.type });
  await enviarPayload("", arquivoAudio, "🎤 mensagem de voz");
}

btnEnviar.addEventListener("click", enviarMensagem);
campoEntrada.addEventListener("keydown", (e) => {
  if (e.key === "Enter") enviarMensagem();
});

btnAnexar.addEventListener("click", () => inputArquivo.click());
inputArquivo.addEventListener("change", () => {
  if (inputArquivo.files.length > 0) selecionarArquivo(inputArquivo.files[0]);
});
chipAnexoRemover.addEventListener("click", limparAnexoSelecionado);

btnLimpar.addEventListener("click", async () => {
  await fetch("/api/limpar", { method: "POST" });
  chat.innerHTML = "";
  adicionarBolha("Memória apagada. Começando do zero.", "juju");
});

// ============================================================
// GRAVAÇÃO DE ÁUDIO PELO MICROFONE
// ============================================================

let gravador = null;
let pedacosAudio = [];
let estaGravando = false;
let avisoGravando = null;

function escolherTipoDeGravacao() {
  // navegadores diferentes suportam formatos diferentes — escolhe o
  // primeiro que o navegador atual souber gravar
  const candidatos = ["audio/webm", "audio/mp4", "audio/ogg"];
  if (!window.MediaRecorder) return "";
  for (const tipo of candidatos) {
    if (MediaRecorder.isTypeSupported(tipo)) return tipo;
  }
  return "";
}

function mostrarAvisoGravando() {
  avisoGravando = document.createElement("div");
  avisoGravando.className = "aviso-gravando";
  avisoGravando.textContent = "🔴 Gravando — toque no microfone de novo pra enviar";
  document.body.appendChild(avisoGravando);
}

function esconderAvisoGravando() {
  if (avisoGravando) {
    avisoGravando.remove();
    avisoGravando = null;
  }
}

async function iniciarGravacao() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    adicionarBolha("⚠️ Esse navegador não suporta gravação de áudio.", "juju");
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const tipoEscolhido = escolherTipoDeGravacao();
    gravador = tipoEscolhido
      ? new MediaRecorder(stream, { mimeType: tipoEscolhido })
      : new MediaRecorder(stream);
    pedacosAudio = [];

    gravador.ondataavailable = (evento) => {
      if (evento.data && evento.data.size > 0) pedacosAudio.push(evento.data);
    };

    gravador.onstop = () => {
      stream.getTracks().forEach((faixa) => faixa.stop());
      const tipoFinal = gravador.mimeType || "audio/webm";
      // iPhone/Safari grava em "audio/mp4" — como é só áudio (sem vídeo
      // de verdade), salva com extensão .m4a, que o servidor já
      // reconhece direto como áudio puro (evita cair no caminho de
      // vídeo, que depende do ffmpeg estar instalado no servidor)
      const extensao = tipoFinal.includes("mp4")
        ? "m4a"
        : tipoFinal.includes("ogg")
        ? "ogg"
        : "webm";
      const blob = new Blob(pedacosAudio, { type: tipoFinal });
      if (blob.size > 0) {
        enviarAudioGravado(blob, extensao);
      }
    };

    gravador.start();
    estaGravando = true;
    btnMicrofone.classList.add("gravando");
    btnMicrofone.title = "Parar e enviar gravação";
    mostrarAvisoGravando();
  } catch (e) {
    adicionarBolha(
      "⚠️ Não consegui acessar o microfone. Verifique se você deu permissão pro navegador nas configurações do site.",
      "juju"
    );
  }
}

function pararGravacao() {
  if (gravador && estaGravando) {
    gravador.stop();
  }
  estaGravando = false;
  btnMicrofone.classList.remove("gravando");
  btnMicrofone.title = "Gravar áudio";
  esconderAvisoGravando();
}

btnMicrofone.addEventListener("click", () => {
  if (estaGravando) {
    pararGravacao();
  } else {
    iniciarGravacao();
  }
});

carregarEstadoInicial();
campoEntrada.focus();

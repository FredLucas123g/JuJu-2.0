/* ============================================================
   Animação de abertura da Juju (estilo Jarvis)
   - Toca ao abrir a Juju (e de novo só depois de 30 min fora).
   - Clique, Enter, Espaço ou Esc pulam a animação.
   ============================================================ */
(function () {
  const raiz = document.documentElement;
  const tela = document.getElementById("abertura");
  if (!tela) return;

  // O index.html só marca "abrindo" quando a animação deve tocar.
  if (!raiz.classList.contains("abrindo")) {
    tela.remove();
    return;
  }

  try { sessionStorage.setItem("juju_abertura", String(Date.now())); } catch (e) { /* ok */ }

  const log = document.getElementById("abertura-log");
  const barra = document.getElementById("abertura-barra-preenchida");
  const pct = document.getElementById("abertura-pct");
  const saudacao = document.getElementById("abertura-saudacao");
  const relogio = document.getElementById("abertura-relogio");
  const hudTicks = document.getElementById("hud-ticks");

  // ---------- marcas (riscos) em volta do anel externo ----------
  if (hudTicks) {
    const NS = "http://www.w3.org/2000/svg";
    for (let i = 0; i < 120; i++) {
      const longo = i % 5 === 0;
      const ang = (i / 120) * Math.PI * 2;
      const r1 = 226;
      const r2 = longo ? 214 : 220;
      const l = document.createElementNS(NS, "line");
      l.setAttribute("x1", (Math.cos(ang) * r1).toFixed(2));
      l.setAttribute("y1", (Math.sin(ang) * r1).toFixed(2));
      l.setAttribute("x2", (Math.cos(ang) * r2).toFixed(2));
      l.setAttribute("y2", (Math.sin(ang) * r2).toFixed(2));
      l.setAttribute("class", "hud-tick" + (longo ? " longo" : ""));
      hudTicks.appendChild(l);
    }
  }

  // ---------- relógio do canto ----------
  function atualizarRelogio() {
    if (relogio) relogio.textContent = new Date().toLocaleTimeString("pt-BR");
  }
  atualizarRelogio();
  const idRelogio = setInterval(atualizarRelogio, 1000);

  // ---------- controle de tempo (permite pular) ----------
  let pulado = false;
  const pendentes = new Set();

  function esperar(ms) {
    if (pulado) return Promise.resolve();
    return new Promise((resolve) => {
      const fim = () => { clearTimeout(t); pendentes.delete(fim); resolve(); };
      const t = setTimeout(fim, ms);
      pendentes.add(fim);
    });
  }

  function pular() {
    if (pulado) return;
    pulado = true;
    pendentes.forEach((f) => f());
  }

  tela.addEventListener("click", pular);
  function aoTeclar(e) {
    if (["Enter", " ", "Escape"].includes(e.key)) pular();
  }
  document.addEventListener("keydown", aoTeclar);

  // ---------- log de inicialização ----------
  const ETAPAS = [
    "Iniciando núcleo",
    "Carregando personalidade",
    "Sincronizando memória",
    "Calibrando visão",
    "Conectando ferramentas",
    "Verificando acesso",
  ];

  function definirProgresso(valor) {
    const v = Math.min(100, Math.round(valor));
    if (barra) barra.style.width = v + "%";
    if (pct) pct.textContent = v + "%";
  }

  async function digitar(elemento, texto, passo) {
    for (const letra of texto) {
      if (pulado) { elemento.textContent = texto; return; }
      elemento.textContent += letra;
      await esperar(passo);
    }
  }

  async function mostrarEtapa(texto) {
    const linha = document.createElement("div");
    linha.className = "linha-log";
    const seta = document.createElement("span");
    seta.className = "seta";
    seta.textContent = "▸";
    const conteudo = document.createElement("span");
    linha.appendChild(seta);
    linha.appendChild(conteudo);
    log.appendChild(linha);
    await digitar(conteudo, texto + " ...", 9);
    const ok = document.createElement("span");
    ok.className = "ok";
    ok.textContent = "OK";
    linha.appendChild(ok);
  }

  function nomeBonito() {
    const bruto = (tela.dataset.usuario || "").trim();
    if (!bruto) return "";
    return bruto.charAt(0).toUpperCase() + bruto.slice(1);
  }

  // ---------- sequência principal ----------
  async function sequencia() {
    await esperar(400);
    for (let i = 0; i < ETAPAS.length; i++) {
      if (pulado) return;
      await mostrarEtapa(ETAPAS[i]);
      definirProgresso(((i + 1) / ETAPAS.length) * 100);
      await esperar(120);
    }
    if (pulado) return;
    await esperar(150);

    tela.classList.add("nome-on");
    const nome = nomeBonito();
    saudacao.textContent = nome ? `Sistemas online. Bem-vindo, ${nome}.` : "Sistemas online.";
    await esperar(1100);
  }

  async function finalizar() {
    clearInterval(idRelogio);
    definirProgresso(100);
    tela.classList.add("nome-on");
    tela.classList.add("saindo");
    raiz.classList.remove("abrindo");
    raiz.classList.add("revelar");
    await new Promise((r) => setTimeout(r, 800));
    tela.remove();
    document.removeEventListener("keydown", aoTeclar);

    // o olho "acorda" e o cursor vai pro campo de mensagem
    try { if (typeof piscar === "function") piscar(); } catch (e) { /* ok */ }
    const campo = document.getElementById("campo-entrada");
    if (campo) campo.focus();
    setTimeout(() => raiz.classList.remove("revelar"), 2200);
  }

  sequencia().then(finalizar, finalizar);
})();

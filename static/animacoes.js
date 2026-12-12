/* Animações extras da Juju (avatar e chat). Só observa a página; não mexe na lógica do script.js. */
(function () {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const $ = (id) => document.getElementById(id);
  const chat = $("chat"), orb = $("orb"), campo = $("campo-entrada"), enviar = $("btn-enviar");
  const area = document.querySelector(".area-avatar");
  if (!chat || !orb || !area) return;

  // ---------- fundo de estrelas ----------
  const cv = document.createElement("canvas");
  cv.id = "fundo-estrelas";
  document.body.prepend(cv);
  const cx = cv.getContext("2d");
  let W, H, E = [];
  function ajusta() {
    W = cv.width = innerWidth; H = cv.height = innerHeight;
    E = Array.from({ length: Math.min(70, (W * H) / 20000 | 0) }, () => ({
      x: Math.random() * W, y: Math.random() * H, r: Math.random() * 1.3 + .3, v: Math.random() * .18 + .04, f: Math.random() * 6.28,
    }));
  }
  function desenha(t) {
    cx.clearRect(0, 0, W, H);
    for (const e of E) {
      e.y -= e.v; if (e.y < -3) { e.y = H + 3; e.x = Math.random() * W; }
      cx.fillStyle = `rgba(200,150,255,${.15 + .4 * Math.abs(Math.sin(t / 1100 + e.f))})`;
      cx.beginPath(); cx.arc(e.x, e.y, e.r, 0, 6.28); cx.fill();
    }
    requestAnimationFrame(desenha);
  }
  ajusta(); addEventListener("resize", ajusta); requestAnimationFrame(desenha);

  // ---------- aura girando em volta do olho ----------
  const aura = document.createElement("div");
  aura.className = "aura";
  aura.innerHTML = "<i></i><i></i><i></i>";
  area.prepend(aura);

  const marca = (el, classe, ms) => { el.classList.add(classe); setTimeout(() => el.classList.remove(classe), ms); };
  function ondas() {
    for (let i = 0; i < 2; i++) setTimeout(() => {
      const o = document.createElement("div"); o.className = "onda"; area.appendChild(o); setTimeout(() => o.remove(), 1400);
    }, i * 350);
  }
  function fagulhas() {
    for (let i = 0; i < 8; i++) {
      const f = document.createElement("i"), a = Math.random() * 6.28, d = 70 + Math.random() * 50;
      f.className = "fagulha";
      f.style.setProperty("--x", Math.cos(a) * d + "px"); f.style.setProperty("--y", Math.sin(a) * d * .8 + "px");
      area.appendChild(f); setTimeout(() => f.remove(), 1300);
    }
  }

  // ---------- texto da Juju aparecendo palavra por palavra ----------
  function revelar(bolha) {
    if (bolha.childNodes.length !== 1 || bolha.firstChild.nodeType !== 3) return;
    const partes = bolha.textContent.split(/(\s+)/), n = partes.filter((p) => p.trim()).length;
    if (n < 2 || n > 140) return;
    const passo = Math.min(55, 1800 / n);
    bolha.textContent = "";
    let i = 0;
    for (const p of partes) {
      if (!p.trim()) { bolha.appendChild(document.createTextNode(p)); continue; }
      const s = document.createElement("span");
      s.className = "pal"; s.textContent = p; s.style.setProperty("--a", i++ * passo + "ms");
      bolha.appendChild(s);
    }
  }

  // ---------- reage ao que aparece no chat ----------
  new MutationObserver((muts) => {
    for (const m of muts) for (const no of m.addedNodes) {
      if (!(no instanceof HTMLElement) || !no.classList.contains("linha")) continue;
      if (no.classList.contains("digitando")) continue;
      chat.querySelectorAll(".digitando").forEach((d) => d.remove());
      if (!no.classList.contains("juju")) continue;
      const bolha = no.querySelector(".bolha");
      no.classList.add("nova");
      marca(orb, "falando", 1500); ondas(); fagulhas();
      if (bolha && /^\s*(❌|⚠️)/.test(bolha.textContent)) marca(orb, "erro", 600);
      if (bolha) revelar(bolha);
    }
  }).observe(chat, { childList: true });

  // ---------- indicador "digitando..." enquanto ela pensa ----------
  let ligado = false;
  new MutationObserver(() => {
    const pensando = orb.classList.contains("pensando");
    if (pensando === ligado) return;
    ligado = pensando;
    if (pensando) {
      const l = document.createElement("div");
      l.className = "linha juju digitando";
      l.innerHTML = '<div class="bolha juju"><span></span><span></span><span></span></div>';
      chat.appendChild(l); chat.scrollTop = chat.scrollHeight;
    } else chat.querySelectorAll(".digitando").forEach((d) => d.remove());
  }).observe(orb, { attributes: true, attributeFilter: ["class"] });

  // ---------- o olho "ouve" quando você digita ----------
  let t;
  if (campo) {
    campo.addEventListener("input", () => { orb.classList.add("ouvindo"); clearTimeout(t); t = setTimeout(() => orb.classList.remove("ouvindo"), 1800); });
    campo.addEventListener("blur", () => orb.classList.remove("ouvindo"));
    campo.addEventListener("keydown", (e) => { if (e.key === "Enter") orb.classList.remove("ouvindo"); });
  }

  // ---------- ondinha no botão enviar ----------
  if (enviar) enviar.addEventListener("click", (e) => {
    const r = enviar.getBoundingClientRect(), s = document.createElement("span");
    s.className = "rip"; s.style.left = e.clientX - r.left + "px"; s.style.top = e.clientY - r.top + "px";
    enviar.appendChild(s); setTimeout(() => s.remove(), 650);
  });
})();

// Animação da chegada: "inicialização do sistema" — o orbe liga e acelera, anéis se
// expandem na batida, réguas e varreduras atravessam os monitores, painéis entram com
// dados correndo. Elegante e preciso, no ritmo da música.
//
// Vários monitores = um palco só. O Python abre uma janela por monitor e cada uma
// carrega esta página com (no #, JSON em base64url):
//   papel      "unica" (1 monitor) | "principal" (orbe e painéis) | "lateral" (texto grande)
//   tela       [x, y, w, h] deste monitor;  total: o retângulo de todos;  principal: o do principal
//   batidas    [[segundo, força], ...] da música (ou um BPM fixo)
//   + os dados reais dos painéis (hora, tempo fora, CPU, RAM, temperatura, agenda...)
// As janelas começam juntas: o Python chama chegada.comecar(T), com T em ms desde 1970.
// O WebGL de cada janela desenha só o seu pedaço do palco (setViewOffset), então o orbe
// nasce na emenda e atravessa para o monitor principal, e as varreduras cruzam os dois.
// Quando termina, o título vira "chegada-fim" (o Python fecha e destrói as janelas).
import * as THREE from "./vendor/three.module.min.js";
import { criarOrbe, texturaBrilho } from "./orbe_modelo.js";

// ---------- dados (JSON em base64url, depois do #) ----------
let dados = {};
try {
  const b64 = location.hash.slice(1).replace(/-/g, "+").replace(/_/g, "/");
  const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  dados = JSON.parse(new TextDecoder().decode(bytes));
} catch (e) { dados = {}; }
const DURACAO = Math.max(8, Number(dados.duracao) || 20);
const f = DURACAO / 20;                     // fator de escala da linha do tempo
const $ = id => document.getElementById(id);
const PAPEL = dados.papel || "unica";
document.body.classList.add("papel-" + PAPEL);
const ret = (a, padrao) => (a && a.length === 4) ? { x: a[0], y: a[1], w: a[2], h: a[3] } : padrao;
const TELA = ret(dados.tela, { x: 0, y: 0, w: innerWidth, h: innerHeight });
const TOTAL = ret(dados.total, TELA);
const PRINC = ret(dados.principal, TELA);
const NOME = (dados.nome || "").toUpperCase();   // nome do perfil (vazio sem perfil)

// batidas: da análise da música ou 94 BPM fixos
let BATIDAS = Array.isArray(dados.batidas) && dados.batidas.length ? dados.batidas : [];
if (!BATIDAS.length) for (let t = 0.6, i = 0; t < DURACAO; t += 60 / 94, i++) BATIDAS.push([t, i % 4 ? 0.6 : 1]);
const naBatida = t => { for (const [tb] of BATIDAS) if (tb >= t - 0.02) return tb; return t; };

// aleatório com semente: as janelas montam o MESMO orbe e as MESMAS faíscas
function mulberry32(a) {
  return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}
Math.random = mulberry32(Number(dados.semente) || 20261205);
const aleat = (a, b) => a + Math.random() * (b - a);

// pontos-chave do palco (em pixels do palco inteiro)
const CENTRO_P = { x: PRINC.x + PRINC.w / 2, y: PRINC.y + PRINC.h / 2 };
const VARIAS = TOTAL.w > PRINC.w + 1 || TOTAL.h > PRINC.h + 1;
// emenda: a borda do principal que fica mais perto do centro do palco
const EMENDA = !VARIAS ? CENTRO_P : {
  x: Math.abs(PRINC.x - (TOTAL.x + TOTAL.w / 2)) < Math.abs(PRINC.x + PRINC.w - (TOTAL.x + TOTAL.w / 2)) ? PRINC.x : PRINC.x + PRINC.w,
  y: CENTRO_P.y };

// ---------- palco 1920x1080 escalado para a tela ----------
function encaixarPalco() {
  const e = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
  $("palco").style.transform = `scale(${e}) translate(-50%, -50%)`;
}
window.addEventListener("resize", encaixarPalco);
encaixarPalco();
$("flash").style.setProperty("--fx", `${((EMENDA.x - TELA.x) / TELA.w) * 100}%`);

// ---------- WebGL ----------
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, premultipliedAlpha: false });
renderer.setPixelRatio(1);                   // PC fraco: 1 pixel por pixel basta
renderer.setClearColor(0x000000, 0);
renderer.autoClear = false;
document.body.appendChild(renderer.domElement);
function redimensionar() { renderer.setSize(window.innerWidth, window.innerHeight); }
window.addEventListener("resize", redimensionar);
redimensionar();

// orbe: câmera em perspectiva que sempre olha o orbe de frente; o deslocamento da
// vista põe o orbe no pixel certo do palco (sem ficar torto perto da borda)
const cena = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(35, TOTAL.w / TOTAL.h, 0.1, 100);
const modelo = criarOrbe();
cena.add(modelo.raiz);
function posicionarOrbe(X, Y, dist) {
  camera.position.set(0, 0, dist);
  camera.lookAt(0, 0, 0);
  camera.setViewOffset(TOTAL.w, TOTAL.h,
    (TELA.x - TOTAL.x) - (X - (TOTAL.x + TOTAL.w / 2)),
    (TELA.y - TOTAL.y) - (Y - (TOTAL.y + TOTAL.h / 2)), TELA.w, TELA.h);
}

// palco: câmera ortográfica em pixels do palco inteiro (faíscas, feixes, varreduras)
const festa = new THREE.Scene();
const camFesta = new THREE.OrthographicCamera(-TOTAL.w / 2, TOTAL.w / 2, TOTAL.h / 2, -TOTAL.h / 2, -10, 10);
camFesta.setViewOffset(TOTAL.w, TOTAL.h, TELA.x - TOTAL.x, TELA.y - TOTAL.y, TELA.w, TELA.h);
const P = (X, Y) => [X - TOTAL.x - TOTAL.w / 2, TOTAL.y + TOTAL.h / 2 - Y];

// ---------- faíscas: calculadas no shader a partir do tempo (CPU zero) ----------
const part = { origem: [], vel: [], t0: [], vida: [], tam: [], fase: [], cor: [], k: [], tipo: [] };
function lancar({ t0, X, Y, n, vMin, vMax, tipo = 1, k = 1.5, vida = [1.2, 2.4], tam = [3, 6],
                  ang = [0, Math.PI * 2], espalhar = 0, atraso = 0 }) {
  for (let i = 0; i < n; i++) {
    const a = aleat(ang[0], ang[1]), v = aleat(vMin, vMax);
    const [x, y] = P(X + aleat(-espalhar, espalhar), Y);
    part.origem.push(x, y);
    part.vel.push(Math.cos(a) * v, Math.sin(a) * v);
    part.t0.push(t0 + aleat(0, atraso));
    part.vida.push(aleat(vida[0], vida[1]));
    part.tam.push(aleat(tam[0], tam[1]));
    part.fase.push(aleat(0, 6.28));
    part.cor.push(Math.random());
    part.k.push(k);
    part.tipo.push(tipo);
  }
}
const T_NASCE = 0.6 * f;
const T_ONLINE = naBatida(13.0 * f);
// ignição do orbe: faíscas finas saindo da emenda
lancar({ t0: T_NASCE, X: EMENDA.x, Y: EMENDA.y, n: 220, vMin: 250, vMax: 1300, k: 1.6, vida: [0.9, 1.8],
         tam: [2, 4] });

const gPart = new THREE.BufferGeometry();
const n = part.t0.length;
gPart.setAttribute("position", new THREE.Float32BufferAttribute(new Float32Array(n * 3), 3));
gPart.setAttribute("aOrigem", new THREE.Float32BufferAttribute(part.origem, 2));
gPart.setAttribute("aVel", new THREE.Float32BufferAttribute(part.vel, 2));
for (const nome of ["t0", "vida", "tam", "fase", "cor", "k", "tipo"]) {
  gPart.setAttribute("a" + nome[0].toUpperCase() + nome.slice(1), new THREE.Float32BufferAttribute(part[nome], 1));
}
const uPart = { uT: { value: -1 }, uFim: { value: 1 },
  uCorA: { value: new THREE.Color("#F29A1E") }, uCorB: { value: new THREE.Color("#FFF0C8") } };
const matPart = new THREE.ShaderMaterial({
  uniforms: uPart, transparent: true, depthTest: false, depthWrite: false, blending: THREE.AdditiveBlending,
  vertexShader: `
    attribute vec2 aOrigem; attribute vec2 aVel;
    attribute float aT0; attribute float aVida; attribute float aTam; attribute float aFase;
    attribute float aCor; attribute float aK; attribute float aTipo;
    uniform float uT; uniform float uFim;
    varying float vAlfa; varying float vGiro; varying float vCor; varying float vTipo;
    void main() {
      float d = uT - aT0;
      if (d < 0.0 || d > aVida) { gl_Position = vec4(3.0, 3.0, 3.0, 1.0); gl_PointSize = 0.0; return; }
      float e = exp(-aK * d);
      vec2 p = aOrigem + aVel * (1.0 - e) / aK;
      p.y -= 420.0 * (d - (1.0 - e) / aK) / aK;              // gravidade com arrasto
      gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 0.0, 1.0);
      gl_PointSize = aTam;
      vAlfa = (1.0 - smoothstep(aVida * 0.65, aVida, d)) * uFim;
      vGiro = cos(d * 7.0 + aFase * 3.0);
      vCor = aCor; vTipo = aTipo;
    }`,
  fragmentShader: `
    uniform vec3 uCorA; uniform vec3 uCorB;
    varying float vAlfa; varying float vGiro; varying float vCor; varying float vTipo;
    void main() {
      vec2 c = gl_PointCoord - 0.5;
      vec3 cor = mix(uCorA, uCorB, vCor);
      float a = pow(max(0.0, 1.0 - length(c) * 2.0), 1.6);   // faísca redonda que brilha
      gl_FragColor = vec4(cor * a * 1.4 * vAlfa, a * vAlfa);
    }`,
});
const particulas = new THREE.Points(gPart, matPart);
particulas.frustumCulled = false;
festa.add(particulas);

// ---------- feixes de luz varrendo (palco inteiro) ----------
function texturaFeixe() {
  const c = document.createElement("canvas");
  c.width = 64; c.height = 256;
  const g = c.getContext("2d");
  const img = g.createImageData(64, 256);
  for (let y = 0; y < 256; y++) for (let x = 0; x < 64; x++) {
    const lado = 1 - Math.abs(x - 31.5) / 32;
    const a = lado ** 2.2 * (y / 255) ** 1.6;
    const i = (y * 64 + x) * 4;
    img.data[i] = img.data[i + 1] = img.data[i + 2] = 255;
    img.data[i + 3] = a * 255;
  }
  g.putImageData(img, 0, 0);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}
const TEX_FEIXE = texturaFeixe();
const feixes = [];
const nFeixes = Math.max(4, Math.round(6 * TOTAL.w / 3840));
for (let i = 0; i < nFeixes; i++) {
  const geo = new THREE.PlaneGeometry(60, 2600);
  geo.translate(0, -1300, 0);            // a ponta (o refletor) fica no y = 0
  const mat = new THREE.MeshBasicMaterial({ map: TEX_FEIXE, color: i % 2 ? 0xF29A1E : 0xFFC468,
    transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthTest: false, depthWrite: false });
  const m = new THREE.Mesh(geo, mat);
  const fr = (i + 0.5) / nFeixes;
  const [x, y] = P(TOTAL.x + fr * TOTAL.w, TOTAL.y + TOTAL.h + 60);
  m.position.set(x, y, 0);
  m.rotation.z = Math.PI;                // aponta para cima
  m.userData = { base: (fr - 0.5) * -0.6, fase: i * 1.7, vel: 0.9 + (i % 3) * 0.25 };
  festa.add(m);
  feixes.push(m);
}

// varredura vertical: uma linha de luz que atravessa o palco inteiro (os dois monitores)
const matScan = new THREE.MeshBasicMaterial({ map: TEX_FEIXE, color: 0xFFC468, transparent: true, opacity: 0,
  blending: THREE.AdditiveBlending, depthTest: false, depthWrite: false });
const scan = new THREE.Mesh(new THREE.PlaneGeometry(90, TOTAL.h * 1.2), matScan);
scan.rotation.z = Math.PI / 2;
festa.add(scan);
const scanLinha = new THREE.Mesh(new THREE.PlaneGeometry(2, TOTAL.h),
  new THREE.MeshBasicMaterial({ color: 0xFFF0C8, transparent: true, opacity: 0, blending: THREE.AdditiveBlending,
    depthTest: false, depthWrite: false }));
festa.add(scanLinha);
const VARREDURAS = [];                   // instantes em que uma varredura começa

// ---------- números que contam até o valor ----------
const contagens = [];
function contar(el, alvo, duracao, formato) { contagens.push({ el, alvo, duracao, formato, inicio: null }); }
function atualizarContagens(t) {
  for (const c of contagens) {
    if (c.inicio === null) c.inicio = t;
    const p = Math.min(1, (t - c.inicio) / c.duracao);
    c.el.textContent = c.formato(c.alvo * (1 - (1 - p) ** 3), p >= 1);
  }
}
const doisDig = n => String(Math.floor(n)).padStart(2, "0");
function hms(seg) {
  seg = Math.max(0, Math.floor(seg));
  return `${doisDig(seg / 3600)}:${doisDig((seg % 3600) / 60)}:${doisDig(seg % 60)}`;
}

// ---------- o que acontece em cada momento ----------
let foraContando = false, foraInicio = 0, relogioLigado = false, flash = 0;
const ligados = [];

function ligarPainel(nome) {
  const p = $("p-" + nome);
  p.classList.add("ligado");
  if (getComputedStyle(p).display !== "none") ligados.push(p);
  for (const id of ["lig-" + nome, "pt-" + nome]) if ($(id)) $(id).classList.add("ligada");
}
function onda(id) {
  const o = $(id);
  o.classList.remove("ativa");
  void o.getBoundingClientRect();
  o.classList.add("ativa");
}

function painelHora() {
  ligarPainel("hora");
  $("data").textContent = dados.data || "";
  const agora = new Date();
  contar($("hora"), agora.getHours() * 60 + agora.getMinutes(), 1.1,
    (v, fim) => fim ? (relogioLigado = true, relogio()) : `${doisDig(v / 60)}:${doisDig(v % 60)}`);
  contar($("seg"), agora.getSeconds(), 1.1, v => doisDig(v));
}
function relogio() {
  const d = new Date();
  $("seg").textContent = doisDig(d.getSeconds());
  return `${doisDig(d.getHours())}:${doisDig(d.getMinutes())}`;
}
function painelFora(t) {
  ligarPainel("fora");
  const seg = Number(dados.fora_seg) || 0;
  $("fora-texto").textContent = (dados.fora_texto || "").toUpperCase();
  contar($("fora"), seg, 1.6, (v, fim) => {
    if (fim && !foraContando) { foraContando = true; foraInicio = tempoAtual() - seg; }
    return hms(v);
  });
}
function painelSistema() {
  ligarPainel("sistema");
  const cpu = Number(dados.cpu) || 0, ram = Number(dados.ram_pct) || 0, temp = Number(dados.temp) || 0;
  contar($("cpu"), cpu, 1.3, v => Math.round(v));
  contar($("ram"), ram, 1.3, v => Math.round(v));
  contar($("temp"), temp, 1.3, v => Math.round(v));
  if (temp >= 85) $("barra-temp").classList.add("quente");
  setTimeout(() => {
    for (const [id, v] of [["b-cpu", cpu], ["b-ram", ram], ["b-temp", Math.min(100, temp)]]) {
      const el = $(id);
      el.style.transition = "width 1.3s cubic-bezier(.2,.8,.2,1)";
      el.style.width = Math.max(1, v) + "%";
    }
  }, 120);
}
function painelAgenda() {
  ligarPainel("agenda");
  const lista = $("eventos");
  const eventos = (dados.eventos || []).slice(0, 4);
  if (!eventos.length) {
    lista.innerHTML = '<div class="vazio">NENHUM EVENTO NOS<br>PRÓXIMOS 7 DIAS</div>';
    return;
  }
  eventos.forEach((ev, i) => {
    const linha = document.createElement("div");
    linha.className = "evento";
    const q = document.createElement("div");
    q.innerHTML = '<div class="quando"></div><div class="tipo"></div>';
    q.querySelector(".quando").textContent = ev.quando || "";
    q.querySelector(".tipo").textContent = (ev.tipo || "").toUpperCase();
    const t = document.createElement("div");
    t.className = "texto";
    t.textContent = ev.texto || "";
    linha.append(q, t);
    lista.appendChild(linha);
    setTimeout(() => linha.classList.add("ligado"), 200 + i * 160);
  });
}
function painelLog() {
  ligarPainel("log");
  const linhas = dados.log || [["NÚCLEO", "OK"], ["VOZ", "OK"], ["OUVIDO", "OK"]];
  const log = $("log");
  let i = 0;
  const escrever = () => {
    if (i >= linhas.length) {
      log.lastChild && log.lastChild.insertAdjacentHTML("beforeend", '<span class="cursor"></span>');
      return;
    }
    const [nome, estado, alerta] = linhas[i++];
    const linha = document.createElement("div");
    linha.textContent = `> ${nome} ${".".repeat(Math.max(2, 30 - nome.length - estado.length))} `;
    const s = document.createElement("span");
    s.className = alerta ? "alerta" : "ok";
    s.textContent = estado;
    linha.appendChild(s);
    log.appendChild(linha);
    setTimeout(escrever, Math.max(200, 300 * f));
  };
  escrever();
}
function painelSessao() {
  ligarPainel("sessao");
  $("usuario").textContent = NOME || "—";
  $("uptime").textContent = dados.uptime || "—";
  $("saiu").textContent = dados.saiu || "—";
}
function online() {
  $("online").classList.add("ligado");
  $("bemvindo").textContent = NOME ? `USUÁRIO ${NOME} · STATUS EM CASA` : "STATUS EM CASA";
  onda("onda2");
  flash = 0.6;
}
// réguas: desenham-se da esquerda para a direita do palco inteiro em 1 s (um monitor depois do outro)
$("reguas").style.transitionDuration = `${(TELA.w / TOTAL.w).toFixed(3)}s`;
$("reguas").style.transitionDelay = `${((TELA.x - TOTAL.x) / TOTAL.w).toFixed(3)}s`;
if (BATIDAS.length > 2) {
  const passos = BATIDAS.slice(1).map((b, i) => b[0] - BATIDAS[i][0]).sort((a, b) => a - b);
  document.querySelector("#sinal .rotulo span:last-child").textContent =
    `${Math.round(60 / passos[passos.length >> 1])} BPM`;
}

// inicialização (monitor lateral): etapas que acendem uma a uma e a barra que enche
const ETAPAS = ["NÚCLEO", "OUVIDO", "VOZ", "AGENDA", "SENSORES", "HUD"];
function boot(i) {
  const e = $("etapas").children[i];
  if (e) e.classList.add("ok");
}
$("etapas").innerHTML = ETAPAS.map(n => `<span>${n}</span>`).join("");
$("telemetria").textContent = [
  `CPU ${Math.round(Number(dados.cpu) || 0)}%`,
  `RAM ${Math.round(Number(dados.ram_pct) || 0)}%`,
  `${Math.round(Number(dados.temp) || 0)} °C`,
  `${(dados.eventos || []).length} EVENTO${(dados.eventos || []).length === 1 ? "" : "S"}`,
  `PC LIGADO HÁ ${dados.uptime || "—"}`,
].join("  ·  ");

// equalizador do monitor lateral
const barras = [];
if (PAPEL === "lateral") for (let i = 0; i < 96; i++) {
  const b = document.createElement("i");
  $("equalizador").appendChild(b);
  barras.push(b);
}

// momento (em segundos, para 20 s; os marcados com batida esperam a próxima batida)
const roteiro = [];
const em = (t, fn, batida = false) => roteiro.push({ t: batida ? naBatida(t * f) : t * f, fn, feito: false });
em(0.05, () => $("varredura").classList.add("ativa"));
em(0.3, () => $("grade").classList.add("ligada"));
em(0.6, () => { flash = 1.0; if (!VARIAS) onda("onda1"); });
em(1.2, () => $("titulo").classList.add("ligado"), true);
em(3.0, () => { $("anel3").classList.add("ligado"); $("topo").classList.add("ligado"); onda("onda1"); }, true);
em(3.4, () => $("anel1").classList.add("ligado"), true);
em(3.8, () => { $("anel2").classList.add("ligado"); $("mira").classList.add("ligado"); }, true);
if (PAPEL === "unica") {
  em(4.0, painelHora, true); em(5.2, painelFora, true); em(6.4, painelSistema, true);
  em(7.6, painelAgenda, true); em(8.8, painelLog, true); em(10.0, painelSessao, true);
} else {
  em(4.0, painelHora, true); em(5.4, painelFora, true);           // lateral
  em(4.4, painelSistema, true); em(5.8, painelAgenda, true);      // principal
  em(7.2, painelLog, true); em(8.6, painelSessao, true);
}
em(2.0, () => { $("boot").classList.add("ligado"); $("reguas").classList.add("ligado"); }, true);
ETAPAS.forEach((_, i) => em(2.6 + i * 1.6, () => boot(i), true));
em(7.0, () => $("equalizador").classList.add("ligado"), true);
em(9.5, () => $("telemetria").classList.add("ligado"), true);
roteiro.push({ t: T_ONLINE, fn: () => { online(); $("boot").classList.add("pronto"); VARREDURAS.push(T_ONLINE); }, feito: false });
VARREDURAS.push(T_NASCE + 0.1 * f);
em(18.8, () => document.body.classList.add("saindo"));

// ---------- laço ----------
const facil = x => 1 - (1 - x) ** 3;
const suave = x => x * x * (3 - 2 * x);
function voltaElastica(x) { const c1 = 1.5, c3 = c1 + 1; return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2; }
let T0 = null, anterior = null, terminou = false, ib = -1, ondaLado = 0;
const tempoAtual = () => (performance.timeOrigin + performance.now() - T0) / 1000;

function pulsoEm(t) {
  while (ib < BATIDAS.length - 1 && BATIDAS[ib + 1][0] <= t) { ib++; aoBater(ib, t); }
  if (ib < 0) return 0;
  const [tb, fb] = BATIDAS[ib];
  return fb * Math.exp(-(t - tb) * 7);
}
let lado = 0;
function aoBater(i, t) {
  if (t > 3.5 * f && t < 18.6 * f) {
    lado ^= 1;
    for (const p of ligados) { p.classList.remove(lado ? "pulsoB" : "pulsoA"); p.classList.add(lado ? "pulsoA" : "pulsoB"); }
  }
  if (t > T_NASCE && t < 18.6 * f) for (let k = 0; k < (t > 8.5 * f ? 12 : 6); k++) modelo.soltarFaisca(1.6);
  // anel que se expande do orbe nas batidas fortes
  if (PAPEL !== "lateral" && t > 3.5 * f && t < 18.4 * f && BATIDAS[i][1] >= 0.8) {
    ondaLado ^= 1;
    onda(ondaLado ? "onda1" : "onda2");
  }
}

const PASSO_MIN = 1 / (Number(dados.fps) || 30) - 0.004;   // PC fraco: 30 quadros por segundo bastam
function quadro() {
  if (T0 === null) { requestAnimationFrame(quadro); return; }
  const t = tempoAtual();
  if (t < 0 || (anterior !== null && t - anterior < PASSO_MIN && t < DURACAO)) {
    requestAnimationFrame(quadro);                            // espera a hora combinada / o próximo quadro
    return;
  }
  const dt = anterior === null ? 0.016 : Math.min(Math.max(t - anterior, 0), 0.05);
  anterior = t;

  for (const r of roteiro) if (!r.feito && t >= r.t) { r.feito = true; r.fn(t); }
  atualizarContagens(t);
  if (relogioLigado) $("hora").textContent = relogio();
  if (foraContando) $("fora").textContent = hms(t - foraInicio);

  const pulso = pulsoEm(t);
  const nivel = t < 8.5 * f ? 0.45 : 1.0;               // depois dos 8 s a festa é completa
  const fimFade = Math.max(0, Math.min(1, (t - 18.8 * f) / (1.2 * f)));

  // orbe: nasce na emenda com um tranco, gira muito rápido e vai para o principal
  const entrada = Math.max(0, Math.min(1, (t - T_NASCE) / (2.4 * f)));
  const viagem = suave(Math.max(0, Math.min(1, (t - T_NASCE - 0.5 * f) / (3.0 * f))));
  const X = EMENDA.x + (CENTRO_P.x - EMENDA.x) * viagem, Y = EMENDA.y + (CENTRO_P.y - EMENDA.y) * viagem;
  const escala = entrada <= 0 ? 0.0001
    : voltaElastica(entrada) + Math.sin(t * 1.3) * 0.012 + pulso * 0.07 * nivel;
  const giro = 1.0 + 11 * (1 - facil(Math.min(1, Math.max(0, (t - T_NASCE) / (4.5 * f))))) + pulso * 2 * nivel;
  flash = Math.max(0, flash - dt * 1.8);
  const brilho = Math.min(1, facil(entrada) * 1.1) * (1 - fimFade);
  const nucleo = (0.95 + 0.08 * Math.sin(t * 2.1) + flash * 1.4 + pulso * 0.7 * nivel) * (1 - fimFade);
  modelo.passo(dt, { escala, brilho, giro, nucleo, corErro: 0,
    faiscas: entrada > 0 ? 40 : 0, forcaFaisca: 1.4 });
  posicionarOrbe(X, Y, 9.5 - 2.2 * facil(Math.min(1, t / (6 * f))));

  // festa
  uPart.uT.value = t;
  uPart.uFim.value = 1 - fimFade;
  const luz = Math.min(1, Math.max(0, (t - 7.6 * f) / (1.2 * f))) * (1 - fimFade);
  for (const m of feixes) {
    const u = m.userData;
    m.rotation.z = Math.PI + u.base + 0.42 * Math.sin(t * u.vel + u.fase);
    m.material.opacity = luz * (0.10 + 0.22 * pulso);
  }
  $("flash").style.opacity = Math.min(1, flash * 0.45 + pulso * 0.08 * nivel) * (1 - fimFade);
  if (barras.length && t > 8.4 * f) {
    for (let i = 0; i < barras.length; i++) {
      const onda = 0.5 + 0.5 * Math.sin(i * 0.9 + t * 7.3) * Math.cos(i * 0.37 - t * 3.1);
      barras[i].style.transform = `scaleY(${(0.1 + 0.25 * onda + 0.65 * Math.min(1, pulso * 1.1) * (0.4 + 0.6 * onda)) * (1 - fimFade)})`;
    }
  }
  // varreduras: da esquerda para a direita do palco inteiro em 0,9 s
  let scanX = null;
  for (const tv of VARREDURAS) if (t >= tv && t < tv + 0.9) scanX = (t - tv) / 0.9;
  if (scanX !== null) {
    const [x] = P(TOTAL.x + scanX * TOTAL.w, 0);
    scan.position.set(x - 45, 0, 0);
    scanLinha.position.set(x, 0, 0);
    matScan.opacity = 0.35;
    scanLinha.material.opacity = 0.9;
  } else { matScan.opacity = 0; scanLinha.material.opacity = 0; }
  // barra da inicialização enche até o "SISTEMAS ONLINE"
  if (PAPEL === "lateral") {
    const pr = Math.max(0, Math.min(1, (t - 2.0 * f) / (T_ONLINE - 2.0 * f)));
    $("boot-barra").style.transform = `scaleX(${pr})`;
    $("boot-pct").textContent = String(Math.round(pr * 100)).padStart(3, "0") + "%";
  }

  renderer.clear();
  renderer.render(festa, camFesta);
  renderer.render(cena, camera);

  if (!terminou && t >= DURACAO) {
    terminou = true;
    document.title = "chegada-fim";
    return;                             // para de desenhar: CPU volta a zero
  }
  requestAnimationFrame(quadro);
}

function comecar(T) {
  if (T0 === null) T0 = Number(T) || (performance.timeOrigin + performance.now());
}
// aberta sozinha (sem o Python): começa em 4 s
setTimeout(() => comecar(), 4000);

window.chegada = { comecar, tempo: () => (T0 === null ? 0 : tempoAtual()) };
document.title = "chegada-pronta";
requestAnimationFrame(quadro);

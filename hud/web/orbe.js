// Orbe do Atlas (o pequeno, do canto): o modelo 3D está em orbe_modelo.js.
// Aqui ficam só os estados da conversa e a ligação com o Python.
// O Python manda o estado e o volume por WebChannel (ou pela URL ?estado=...&demo=1).
import * as THREE from "./vendor/three.module.min.js";
import { criarOrbe } from "./orbe_modelo.js";

// Como cada estado se comporta (o orbe passa de um para outro suavemente)
const ESTADOS = {
  dormindo: { escala: 0.62, brilho: 0.35, giro: 0.25, faiscas: 0.3, nucleo: 0.35, pisca: 0 },
  ouvindo:  { escala: 0.86, brilho: 0.95, giro: 0.7,  faiscas: 2.5, nucleo: 0.9,  pisca: 0 },
  pensando: { escala: 0.82, brilho: 0.9,  giro: 2.6,  faiscas: 3.0, nucleo: 0.8,  pisca: 1 },
  falando:  { escala: 0.86, brilho: 1.0,  giro: 0.9,  faiscas: 2.0, nucleo: 1.0,  pisca: 0 },
  erro:     { escala: 0.8,  brilho: 0.9,  giro: 0.5,  faiscas: 1.0, nucleo: 1.0,  pisca: 0 },
};

let alvo = { ...ESTADOS.dormindo }, atual = { ...ESTADOS.dormindo };
let estado = "dormindo", volume = 0, volumeSuave = 0, corErro = 0;

const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, premultipliedAlpha: false });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setClearColor(0x000000, 0);
document.body.appendChild(renderer.domElement);
const cena = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 100);
camera.position.set(0, 0, 4.6);

const modelo = criarOrbe();
cena.add(modelo.raiz);

// ---------- animação ----------
const relogio = new THREE.Clock();
let volumeAnterior = 0, tempo = 0;

function quadro() {
  const dt = Math.min(relogio.getDelta(), 0.05);
  tempo += dt;
  const k = 1 - Math.exp(-dt * 4);          // transição suave (~200-300 ms)
  for (const c in alvo) atual[c] += (alvo[c] - atual[c]) * k;
  volumeSuave += (volume - volumeSuave) * (1 - Math.exp(-dt * 18));
  corErro += ((estado === "erro" ? 1 : 0) - corErro) * k;

  // tamanho: cresce com a sua voz (ouvindo) e pulsa com a Thalita (falando)
  let escala = atual.escala;
  if (estado === "ouvindo") escala += volumeSuave * 0.28;
  if (estado === "falando") escala += volumeSuave * 0.16;
  escala += Math.sin(tempo * 1.3) * 0.012;  // respiração

  // núcleo: pisca quando está pensando; fica vermelho em erro/confirmação
  let n = atual.nucleo;
  if (atual.pisca > 0.05) n *= 0.65 + 0.35 * (0.5 + 0.5 * Math.sin(tempo * 11)) * atual.pisca + (1 - atual.pisca) * 0.35;
  if (estado === "falando") n *= 0.8 + volumeSuave * 0.6;

  // faíscas: ritmo do estado + rajada nas sílabas fortes
  const forca = estado === "pensando" ? 1.5 : 1;
  modelo.orbe.scale.setScalar(escala);       // as faíscas da rajada nascem na casca
  if (estado === "falando" && volumeSuave - volumeAnterior > 0.08) for (let i = 0; i < 10; i++) modelo.soltarFaisca(forca);
  volumeAnterior = volumeSuave;

  modelo.passo(dt, { escala, brilho: atual.brilho, giro: atual.giro, nucleo: n, corErro,
    faiscas: atual.faiscas * 30, forcaFaisca: forca });

  renderer.render(cena, camera);
  requestAnimationFrame(quadro);
}

function redimensionar() {
  const w = window.innerWidth, h = window.innerHeight;
  renderer.setSize(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
window.addEventListener("resize", redimensionar);
redimensionar();
requestAnimationFrame(quadro);

// ---------- ligação com o Python ----------
function mudarEstado(nome) {
  if (!ESTADOS[nome]) return;
  estado = nome;
  alvo = { ...ESTADOS[nome] };
  if (nome === "ouvindo" || nome === "falando") for (let i = 0; i < 25; i++) modelo.soltarFaisca(1.3);
}
function mudarVolume(v) { volume = Math.max(0, Math.min(1, v)); }
// foto(): devolve o quadro atual em PNG (usado só para conferir o visual)
function foto() { renderer.render(cena, camera); return renderer.domElement.toDataURL("image/png"); }
window.atlas = { estado: mudarEstado, volume: mudarVolume, foto };

if (window.qt && window.QWebChannel) {
  new QWebChannel(qt.webChannelTransport, canal => {
    const ponte = canal.objects.ponte;
    ponte.estadoMudou.connect(mudarEstado);
    ponte.volumeMudou.connect(mudarVolume);
    ponte.pronto();
  });
}

// modo de demonstração (para ver no navegador): ?demo=1 passa por todos os estados
const params = new URLSearchParams(location.search);
if (params.get("estado")) mudarEstado(params.get("estado"));
if (params.get("demo")) {
  const ordem = ["dormindo", "ouvindo", "pensando", "falando", "erro"];
  let i = 0;
  setInterval(() => { mudarEstado(ordem[i++ % ordem.length]); }, 3000);
  setInterval(() => { volume = estado === "falando" || estado === "ouvindo" ? Math.random() ** 2 : 0; }, 90);
}
document.title = "orbe-pronto";

// Modelo 3D do orbe do Atlas, separado da página para ser usado em dois lugares:
//   orbe.js     o orbe pequeno do canto (estados da conversa)
//   chegada.js  a animação da chegada (orbe grande no meio da tela)
// Esfera dourada holográfica feita de anéis, arcos, linhas de circuito, pontos e
// faíscas, com um núcleo brilhante. Cada camada gira no seu ritmo.
import * as THREE from "./vendor/three.module.min.js";

export const OURO = new THREE.Color("#E8B14A");          // ouro do doc (anéis e réguas)
export const AMBAR = new THREE.Color("#F29A1E");         // linhas de circuito, mais quentes
export const OURO_CLARO = new THREE.Color("#FFC468");
export const NUCLEO = new THREE.Color("#FFF0C8");
export const VERMELHO = new THREE.Color("#FF6B6B");

// ---------- utilidades ----------
export function texturaBrilho(tamanho = 128, dureza = 2.2) {
  const c = document.createElement("canvas");
  c.width = c.height = tamanho;
  const g = c.getContext("2d");
  const r = tamanho / 2;
  const img = g.createImageData(tamanho, tamanho);
  for (let y = 0; y < tamanho; y++) for (let x = 0; x < tamanho; x++) {
    const d = Math.hypot(x - r, y - r) / r;
    const a = Math.max(0, 1 - d) ** dureza;
    const i = (y * tamanho + x) * 4;
    img.data[i] = img.data[i + 1] = img.data[i + 2] = 255;
    img.data[i + 3] = a * 255;
  }
  g.putImageData(img, 0, 0);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}
const aleat = (a, b) => a + Math.random() * (b - a);
const naEsfera = (lat, lon, r) => new THREE.Vector3(
  r * Math.cos(lat) * Math.cos(lon), r * Math.sin(lat), r * Math.cos(lat) * Math.sin(lon));

/**
 * Cria o orbe. Devolve:
 *   raiz          Group com o orbe e as faíscas (ponha na cena)
 *   orbe          o Group que gira e muda de tamanho
 *   soltarFaisca(forca)
 *   passo(dt, p)  avança um quadro. p = { escala, brilho, giro, nucleo, corErro, faiscas, forcaFaisca }
 *                 (nucleo já calculado; faiscas = quantas por segundo)
 */
export function criarOrbe() {
  const BRILHO = texturaBrilho(128, 2.2);
  const PONTO = texturaBrilho(32, 1.4);

  function materialLinha(opacidade, cor = OURO) {
    return new THREE.LineBasicMaterial({ color: cor, transparent: true, opacity: opacidade,
      blending: THREE.AdditiveBlending, depthWrite: false });
  }
  function materialPontos(tamanho, opacidade, mapa = PONTO) {
    return new THREE.PointsMaterial({ color: OURO_CLARO, size: tamanho, map: mapa, transparent: true,
      opacity: opacidade, blending: THREE.AdditiveBlending, depthWrite: false, sizeAttenuation: true });
  }

  const raiz = new THREE.Group();
  const orbe = new THREE.Group();
  raiz.add(orbe);
  const camadas = [];          // { obj, eixo, velocidade, material, base }
  function camada(obj, velocidade, eixo, material, base) {
    orbe.add(obj);
    camadas.push({ obj, velocidade, eixo: eixo.normalize(), material, base });
  }

  // ---------- 1. casca de circuitos (linhas que andam em latitude/longitude e viram 90°) ----------
  function cascaCircuitos(raio, quantas, opacidade, velocidade, eixo) {
    const pos = [];
    for (let n = 0; n < quantas; n++) {
      let lat = aleat(-1.35, 1.35), lon = aleat(0, Math.PI * 2);
      let p = naEsfera(lat, lon, raio);
      const passos = 2 + Math.floor(Math.random() * 5);
      for (let s = 0; s < passos; s++) {
        const passo = aleat(0.04, 0.22);
        if (Math.random() < 0.5) lon += passo * (Math.random() < 0.5 ? -1 : 1);
        else lat = Math.max(-1.45, Math.min(1.45, lat + passo * (Math.random() < 0.5 ? -1 : 1)));
        const q = naEsfera(lat, lon, raio);
        pos.push(p.x, p.y, p.z, q.x, q.y, q.z);
        p = q;
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    const m = materialLinha(opacidade, AMBAR);
    m.userData.cor = AMBAR;
    camada(new THREE.LineSegments(g, m), velocidade, eixo, m, opacidade);
  }
  cascaCircuitos(1.0, 520, 0.38, 0.12, new THREE.Vector3(0.1, 1, 0.05));
  cascaCircuitos(0.86, 300, 0.26, -0.18, new THREE.Vector3(-0.2, 1, 0.3));
  cascaCircuitos(0.55, 160, 0.32, 0.3, new THREE.Vector3(0.4, 1, -0.2));

  // ---------- 2. poeira de pontos na superfície ----------
  function cascaPontos(raio, quantos, tamanho, opacidade, velocidade, eixo) {
    const pos = new Float32Array(quantos * 3);
    for (let i = 0; i < quantos; i++) {
      const v = new THREE.Vector3(aleat(-1, 1), aleat(-1, 1), aleat(-1, 1)).normalize()
        .multiplyScalar(raio * aleat(0.97, 1.03));
      pos.set([v.x, v.y, v.z], i * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const m = materialPontos(tamanho, opacidade);
    camada(new THREE.Points(g, m), velocidade, eixo, m, opacidade);
  }
  cascaPontos(1.02, 2200, 0.04, 0.7, 0.1, new THREE.Vector3(0, 1, 0.1));
  cascaPontos(0.7, 700, 0.03, 0.6, -0.25, new THREE.Vector3(0.3, 1, 0));

  // ---------- 3. anéis e arcos inclinados, com marcas de régua ----------
  function arco(raio, inicio, tamanho, marcas, opacidade, velocidade, inclinacao) {
    const pts = [];
    const n = 96;
    for (let i = 0; i <= n; i++) {
      const a = inicio + (tamanho * i) / n;
      pts.push(new THREE.Vector3(Math.cos(a) * raio, 0, Math.sin(a) * raio));
    }
    const grupo = new THREE.Group();
    const m = materialLinha(opacidade);
    grupo.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), m));
    if (marcas) {
      const seg = [];
      for (let i = 0; i < marcas; i++) {
        const a = inicio + (tamanho * i) / marcas;
        const c = i % 5 === 0 ? 0.07 : 0.035;
        seg.push(Math.cos(a) * raio, 0, Math.sin(a) * raio,
          Math.cos(a) * (raio + c), 0, Math.sin(a) * (raio + c));
      }
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(seg, 3));
      grupo.add(new THREE.LineSegments(g, m));
    }
    grupo.rotation.set(inclinacao.x, inclinacao.y, inclinacao.z);
    const pivo = new THREE.Group();
    pivo.add(grupo);
    camada(pivo, velocidade, new THREE.Vector3(0, 1, 0).applyEuler(grupo.rotation), m, opacidade);
  }
  arco(1.12, 0, Math.PI * 1.6, 120, 0.7, 0.35, new THREE.Euler(0.35, 0, 0.2));
  arco(1.2, 1, Math.PI * 0.9, 60, 0.55, -0.22, new THREE.Euler(-0.5, 0, -0.4));
  arco(0.95, 2, Math.PI * 1.2, 0, 0.6, 0.5, new THREE.Euler(1.2, 0.3, 0));
  arco(0.72, 0, Math.PI * 1.85, 80, 0.75, -0.6, new THREE.Euler(0.9, 0, 0.8));
  arco(0.42, 0.5, Math.PI * 1.5, 0, 0.9, 1.1, new THREE.Euler(-0.3, 0, 1.1));
  arco(0.3, 2.5, Math.PI * 1.3, 0, 0.9, -1.5, new THREE.Euler(1.4, 0.2, 0.3));

  // ---------- 4. núcleo brilhante e halo ----------
  const matNucleo = new THREE.SpriteMaterial({ map: BRILHO, color: NUCLEO, transparent: true,
    blending: THREE.AdditiveBlending, depthWrite: false });
  const nucleo = new THREE.Sprite(matNucleo);
  orbe.add(nucleo);
  const matHalo = new THREE.SpriteMaterial({ map: texturaBrilho(128, 3.0), color: OURO, transparent: true,
    opacity: 0.45, blending: THREE.AdditiveBlending, depthWrite: false });
  const halo = new THREE.Sprite(matHalo);
  halo.scale.setScalar(3.4);
  orbe.add(halo);

  // ---------- 5. faíscas soltas em volta ----------
  const MAX_FAISCAS = 400;
  const fPos = new Float32Array(MAX_FAISCAS * 3);
  const fVel = new Float32Array(MAX_FAISCAS * 3);
  const fVida = new Float32Array(MAX_FAISCAS);
  const gFaiscas = new THREE.BufferGeometry();
  gFaiscas.setAttribute("position", new THREE.BufferAttribute(fPos, 3));
  const matFaiscas = materialPontos(0.07, 1.0);
  const faiscas = new THREE.Points(gFaiscas, matFaiscas);
  faiscas.frustumCulled = false;
  raiz.add(faiscas);
  let proximaFaisca = 0;
  function soltarFaisca(forca = 1) {
    const i = proximaFaisca;
    proximaFaisca = (proximaFaisca + 1) % MAX_FAISCAS;
    const d = new THREE.Vector3(aleat(-1, 1), aleat(-1, 1), aleat(-1, 1)).normalize();
    const r = orbe.scale.x * 1.02;
    fPos.set([d.x * r, d.y * r, d.z * r], i * 3);
    const v = aleat(0.15, 0.6) * forca;
    fVel.set([d.x * v, d.y * v, d.z * v], i * 3);
    fVida[i] = aleat(0.5, 1.4);
  }
  for (let i = 0; i < MAX_FAISCAS; i++) { fVida[i] = 0; fPos[i * 3 + 2] = 999; }

  // ---------- um quadro ----------
  const eixoTemp = new THREE.Quaternion();
  let acumulador = 0;
  function passo(dt, p) {
    const corErro = p.corErro || 0;
    orbe.scale.setScalar(Math.max(0.0001, p.escala));

    for (const c of camadas) {
      eixoTemp.setFromAxisAngle(c.eixo, c.velocidade * p.giro * dt);
      c.obj.quaternion.premultiply(eixoTemp);
      c.material.opacity = c.base * p.brilho;
      c.material.color.copy(c.material.userData.cor || (c.material.isPointsMaterial ? OURO_CLARO : OURO)).lerp(VERMELHO, corErro);
    }
    orbe.rotation.y += dt * 0.05 * p.giro;

    nucleo.scale.setScalar(0.55 + p.nucleo * 0.45);
    matNucleo.opacity = Math.min(1, 0.25 + p.nucleo);
    matNucleo.color.copy(NUCLEO).lerp(VERMELHO, corErro);
    matHalo.opacity = 0.18 + 0.4 * p.brilho;
    matHalo.color.copy(AMBAR).lerp(VERMELHO, corErro);

    acumulador += dt * p.faiscas;
    while (acumulador >= 1) { soltarFaisca(p.forcaFaisca || 1); acumulador--; }
    for (let i = 0; i < MAX_FAISCAS; i++) {
      if (fVida[i] <= 0) { fPos[i * 3 + 2] = 999; continue; }   // escondida atrás da câmera
      fVida[i] -= dt;
      for (let e = 0; e < 3; e++) { fPos[i * 3 + e] += fVel[i * 3 + e] * dt; fVel[i * 3 + e] *= 0.985; }
    }
    gFaiscas.attributes.position.needsUpdate = true;
    matFaiscas.opacity = 0.9 * Math.max(0.3, p.brilho);
    matFaiscas.color.copy(OURO_CLARO).lerp(VERMELHO, corErro);
  }

  return { raiz, orbe, soltarFaisca, passo };
}

// Atlas — o caminho do "mouse do Atlas": matemática pura, sem GNOME (dá para testar com node/gjs).
//
// Um movimento de mão de gente não é reto nem tem velocidade constante:
//   - a trajetória é uma curva de Bézier cúbica com os dois pontos de controle FORA da reta,
//     afastados proporcionalmente à distância (às vezes para o mesmo lado, às vezes em "S");
//   - a velocidade segue o perfil de "mínimo solavanco" (começa devagar, acelera, freia);
//   - um tremor leve (duas senoides com fase sorteada) que some no começo e no fim;
//   - às vezes (~30%) passa um pouco do alvo e volta numa correção curtinha;
//   - a duração segue a lei de Fitts: longe demora mais, mas não proporcionalmente.

export const DURACAO_MIN = 450;     // ms
export const DURACAO_MAX = 1000;    // ms
export const CHANCE_PASSAR = 0.3;   // chance de passar do alvo e voltar
const LARGURA_ALVO = 24;            // "W" da lei de Fitts (px de um botão típico)

/** Perfil de mínimo solavanco: 0→1, velocidade zero nas pontas, pico no meio. */
export function suavizar(t) {
    t = Math.min(1, Math.max(0, t));
    return t * t * t * (10 + t * (-15 + 6 * t));
}

function bezier(s, u) {
    const v = 1 - u;
    const a = v * v * v, b = 3 * v * v * u, c = 3 * v * u * u, d = u * u * u;
    return [
        a * s.p0[0] + b * s.c1[0] + c * s.c2[0] + d * s.p3[0],
        a * s.p0[1] + b * s.c1[1] + c * s.c2[1] + d * s.p3[1],
    ];
}

/** Lei de Fitts aproximada: T = a + b·log2(D/W + 1), presa entre 450 e 1000 ms. */
export function duracaoFitts(distancia, aleatorio = Math.random) {
    const base = 330 + 120 * Math.log2(distancia / LARGURA_ALVO + 1);
    const jeito = 0.92 + 0.16 * aleatorio();      // ninguém repete o mesmo tempo
    return Math.round(Math.min(DURACAO_MAX, Math.max(DURACAO_MIN, base * jeito)));
}

function entre(aleatorio, a, b) {
    return a + (b - a) * aleatorio();
}

/** Um segmento curvo de p0 a p3 com pontos de controle fora da reta. */
function curva(p0, p3, aleatorio, forca) {
    const dx = p3[0] - p0[0], dy = p3[1] - p0[1];
    const d = Math.hypot(dx, dy) || 1;
    const nx = -dy / d, ny = dx / d;                 // normal da reta
    const lado = aleatorio() < 0.5 ? -1 : 1;
    const limite = 220;                              // nem em telas enormes vira um arco gigante
    const desvio1 = Math.min(limite, d * entre(aleatorio, 0.10, 0.26) * forca) * lado;
    // 70%: os dois controles do mesmo lado (arco); 30%: lados opostos (um "S" suave)
    const lado2 = aleatorio() < 0.7 ? 1 : -0.6;
    const desvio2 = Math.min(limite, d * entre(aleatorio, 0.04, 0.18) * forca) * lado * lado2;
    const t1 = entre(aleatorio, 0.2, 0.4), t2 = entre(aleatorio, 0.6, 0.85);
    return {
        p0,
        c1: [p0[0] + dx * t1 + nx * desvio1, p0[1] + dy * t1 + ny * desvio1],
        c2: [p0[0] + dx * t2 + nx * desvio2, p0[1] + dy * t2 + ny * desvio2],
        p3,
    };
}

/**
 * Planeja o movimento de `de` até `para` ([x, y] em pixels lógicos).
 * Devolve {duracao, segmentos: [{p0, c1, c2, p3, inicio, duracao}], tremor}.
 */
export function planejar(de, para, aleatorio = Math.random) {
    const dx = para[0] - de[0], dy = para[1] - de[1];
    const d = Math.hypot(dx, dy);
    if (d < 2)
        return {duracao: 0, segmentos: [], tremor: null};

    const duracao = duracaoFitts(d, aleatorio);
    const segmentos = [];
    if (d > 80 && aleatorio() < CHANCE_PASSAR) {
        // passa do alvo um tiquinho (na direção do movimento, meio de lado) e volta
        const ux = dx / d, uy = dy / d;
        const alem = Math.min(26, d * entre(aleatorio, 0.03, 0.06) + 4);
        const lado = entre(aleatorio, -0.35, 0.35) * alem;
        const passou = [para[0] + ux * alem - uy * lado, para[1] + uy * alem + ux * lado];
        const principal = Math.round(duracao * entre(aleatorio, 0.78, 0.84));
        segmentos.push({...curva(de, passou, aleatorio, 1), inicio: 0, duracao: principal});
        segmentos.push({...curva(passou, para, aleatorio, 0.4), inicio: principal,
            duracao: duracao - principal});
    } else {
        segmentos.push({...curva(de, para, aleatorio, 1), inicio: 0, duracao});
    }
    // tremor de mão: amplitude pequena (≤ ~1,3 px), frequências diferentes em x e y
    const tremor = {
        amp: Math.min(1.3, 0.5 + d / 1500),
        fx: entre(aleatorio, 9, 14), fy: entre(aleatorio, 8, 13),
        ax: entre(aleatorio, 0, 2 * Math.PI), ay: entre(aleatorio, 0, 2 * Math.PI),
    };
    return {duracao, segmentos, tremor};
}

/** Onde o cursor está `ms` milissegundos depois do começo do plano. */
export function posicao(plano, ms) {
    const segs = plano.segmentos;
    if (segs.length === 0)
        return null;
    let s = segs[segs.length - 1];
    for (const seg of segs) {
        if (ms < seg.inicio + seg.duracao) {
            s = seg;
            break;
        }
    }
    const u = s.duracao > 0 ? (ms - s.inicio) / s.duracao : 1;
    const [x, y] = bezier(s, suavizar(u));
    const t = plano.duracao > 0 ? Math.min(1, Math.max(0, ms / plano.duracao)) : 1;
    const tr = plano.tremor;
    if (!tr || t >= 1)
        return [x, y];
    const env = Math.sin(Math.PI * t);     // zero no começo e no fim
    const seg = ms / 1000;
    return [
        x + tr.amp * env * Math.sin(2 * Math.PI * tr.fx * seg + tr.ax),
        y + tr.amp * env * Math.sin(2 * Math.PI * tr.fy * seg + tr.ay),
    ];
}

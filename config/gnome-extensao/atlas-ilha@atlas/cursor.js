// Atlas — o "mouse do Atlas": um cursor só VISUAL, a gotinha branca de olhinhos da ilha.
//
// É um ator do gnome-shell desenhado com Cairo (St.DrawingArea) por cima de tudo
// (Main.layoutManager.uiGroup, sempre levantado para o topo), com reactive=false: nunca pega
// clique, nunca mexe no ponteiro do usuário e nunca injeta evento nenhum. Ele só MOSTRA onde o
// Atlas vai clicar; o clique de verdade é outra ferramenta, que espera a duração devolvida.
//
// Movimento (ver trajeto.js): Bézier cúbica fora da reta, mínimo solavanco, tremor leve, às
// vezes passa do alvo e volta, duração pela lei de Fitts (450–1000 ms). Os olhinhos olham
// para onde ele está indo. Ao chegar com clique: "apertadinha" (squash com molinha) e um
// anelzinho que cresce e some. Parado ~2 s, some num fade. Aparece de onde estava da última
// vez (ou do canto do rostinho da ilha, no topo da tela principal, na primeira vez).
//
// CPU: nenhum timer contínuo. Só há quadros (Clutter.Timeline, no relógio do compositor)
// durante o movimento e o clique; parado não desenha nada.
import Cairo from 'cairo';
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {planejar, posicao} from './trajeto.js';

const TAM = 44;                 // lado do desenho (px lógicos); a gotinha mede ~34 px de ponta a ponta
const R = 12;                   // raio do corpo
const PONTA = [5, 5];           // a ponta da gota (o "hotspot"): é ela que fica no alvo
const DIST_PONTA = 1.45 * R;    // da ponta ao centro do corpo, na diagonal
const CENTRO = [PONTA[0] + DIST_PONTA * Math.SQRT1_2, PONTA[1] + DIST_PONTA * Math.SQRT1_2];
const ABERTURA = Math.PI / 3;   // onde o "pescoço" da gota encosta no corpo (± a partir da ponta)

export const CLIQUE_MS = 220;   // apertadinha (aperta ~75 ms, volta com molinha)
const ANEL_MS = 420;
const ANEL_RAIO = 18;
const SURGIR_MS = 140;
const SUMIR_MS = 320;
const PARADO_MS = 2000;         // depois disso parado, some

// cores do rosto da ilha (hud/ilha/rosto.py)
const TINTA = [16 / 255, 16 / 255, 20 / 255];
const GRADIENTE = [
    [0.0, 255, 255, 255],
    [0.55, 250, 250, 252],
    [0.80, 238, 241, 247],
    [0.93, 220, 226, 238],
    [1.0, 196, 204, 220],
];

/** Contorno da gota: corpo redondo e um biquinho arredondado apontando para PONTA. */
function caminhoGota(cr) {
    const [cx, cy] = CENTRO;
    const [tx, ty] = PONTA;
    const a = Math.atan2(ty - cy, tx - cx);
    const t1 = a + ABERTURA, t2 = a - ABERTURA;
    const p1 = [cx + R * Math.cos(t1), cy + R * Math.sin(t1)];
    const p2 = [cx + R * Math.cos(t2), cy + R * Math.sin(t2)];
    const k = R * 0.5;
    const perto = 0.12;     // quanto os controles da ponta se afastam dela (ponta arredondada)
    cr.newPath();
    cr.moveTo(tx, ty);
    // chega em p1 andando no sentido do arco (tangente (-sen, cos))
    cr.curveTo(tx + (p1[0] - tx) * perto, ty + (p1[1] - ty) * perto,
        p1[0] + k * Math.sin(t1), p1[1] - k * Math.cos(t1),
        p1[0], p1[1]);
    cr.arc(cx, cy, R, t1, t2 + 2 * Math.PI);
    cr.curveTo(p2[0] - k * Math.sin(t2), p2[1] + k * Math.cos(t2),
        tx + (p2[0] - tx) * perto, ty + (p2[1] - ty) * perto,
        tx, ty);
    cr.closePath();
}

/** Molinha da apertadinha: 0 → 1 (apertado) → um tiquinho negativo → 0. */
function aperto(p) {
    if (p <= 0 || p >= 1)
        return 0;
    if (p < 0.35)
        return Math.sin((p / 0.35) * Math.PI / 2);
    const q = (p - 0.35) / 0.65;
    return Math.cos(q * Math.PI * 1.5) * (1 - q);
}

export class CursorAtlas {
    constructor() {
        this._ator = null;
        this._pos = null;           // [x, y] da ponta, em coordenadas da tela
        this._olhar = [0, 0];       // −1..1: para onde os olhinhos olham
        this._fechar = 0;           // 0..1: olhinhos fechando (^ ^) na apertadinha
        this._linha = null;         // Clutter.Timeline do movimento/clique
        this._espera = 0;           // timeout do "sumir depois de parado"
        this._aneis = new Set();
        this._semAtalho = false;    // unredirect desligado enquanto aparece (tela cheia)
    }

    // ------------------------------------------------------------ API (o D-Bus chama)
    /** Vai até (x, y) e, se clicar, faz a apertadinha. Devolve a duração total em ms. */
    ir(x, y, clicar) {
        this._criar();
        this._pararTudo();
        const alvo = this._limitar(x, y);
        const de = this._pos ?? this._inicio();
        const plano = planejar(de, alvo);
        const total = plano.duracao + (clicar ? CLIQUE_MS : 0);

        const ator = this._ator;
        const parent = ator.get_parent();
        parent?.set_child_above_sibling(ator, null);    // por cima de tudo o que abriu depois
        if (!ator.visible || ator.opacity < 255) {
            this._colocar(de);
            ator.show();
            this._atalho(false);
            ator.ease({opacity: 255, duration: SURGIR_MS, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        }

        let antes = de, msAntes = 0;
        this._rodar(total, ms => {
            if (ms < plano.duracao) {
                const p = posicao(plano, ms);
                this._colocar(p);
                // olhinhos: direção da velocidade, suavizada
                const dt = Math.max(1, ms - msAntes);
                const vx = (p[0] - antes[0]) / dt, vy = (p[1] - antes[1]) / dt;
                const v = Math.hypot(vx, vy);
                const forca = Math.min(1, v / 0.5);
                const ox = v > 0.01 ? vx / v * forca : this._olhar[0];
                const oy = v > 0.01 ? vy / v * forca : this._olhar[1];
                this._olhar = [this._olhar[0] + (ox - this._olhar[0]) * 0.3,
                    this._olhar[1] + (oy - this._olhar[1]) * 0.3];
                antes = p;
                msAntes = ms;
            } else {
                if (antes !== alvo) {
                    this._colocar(alvo);
                    antes = alvo;
                    if (clicar)
                        this._anel(alvo);
                }
                // apertadinha: estica para os lados, achata e fecha os olhinhos; depois volta
                const k = clicar ? aperto((ms - plano.duracao) / CLIQUE_MS) : 0;
                this._ator.set_scale(1 + 0.2 * k, 1 - 0.22 * k);
                this._fechar = Math.max(0, k);
                this._olhar = [this._olhar[0] * 0.85, this._olhar[1] * 0.85 + 0.04];
            }
            this._ator.queue_repaint();
        }, () => {
            this._colocar(alvo);
            this._ator.set_scale(1, 1);
            this._fechar = 0;
            this._ator.queue_repaint();
            this._agendarSumir();
        });
        return total;
    }

    /** Some já (fade curtinho), lembrando onde estava. */
    esconder() {
        this._pararTudo();
        this._sumir();
    }

    destruir() {
        this._pararTudo();
        for (const anel of this._aneis)
            anel.destroy();
        this._aneis.clear();
        this._ator?.destroy();
        this._ator = null;
        this._atalho(true);
    }

    /**
     * Jogo/vídeo em tela cheia pode ir direto para a tela (unredirect/scanout) e passar por
     * cima de tudo; enquanto a gotinha aparece, isso fica desligado. Sempre em par.
     */
    _atalho(liga) {
        if (liga === !this._semAtalho)
            return;
        try {
            if (liga)
                global.compositor.enable_unredirect();
            else
                global.compositor.disable_unredirect();
            this._semAtalho = !liga;
        } catch (e) {
            console.warn(`Atlas: cursor sem unredirect: ${e.message}`);
        }
    }

    // ------------------------------------------------------------ por dentro
    _criar() {
        if (this._ator)
            return;
        this._ator = new St.DrawingArea({
            width: TAM, height: TAM, reactive: false, can_focus: false, track_hover: false,
            opacity: 0, visible: false,
        });
        this._ator.set_pivot_point(PONTA[0] / TAM, PONTA[1] / TAM);   // aperta em volta da ponta
        this._ator.connect('repaint', area => this._desenhar(area));
        Main.layoutManager.uiGroup.add_child(this._ator);
    }

    /** Primeira vez: sai do cantinho do rosto da ilha (topo da tela principal). */
    _inicio() {
        const m = Main.layoutManager.primaryMonitor;
        if (!m)
            return [40, 40];
        return [m.x + Math.max(0, (m.width - 340) / 2) + 30, m.y + 36 + 46];
    }

    _limitar(x, y) {
        const w = global.stage.width, h = global.stage.height;
        return [Math.min(Math.max(0, x), Math.max(0, w - 1)), Math.min(Math.max(0, y), Math.max(0, h - 1))];
    }

    _colocar(p) {
        this._pos = [p[0], p[1]];
        this._ator.set_position(p[0] - PONTA[0], p[1] - PONTA[1]);
    }

    _rodar(duracao, quadro, fim) {
        if (duracao <= 0) {
            fim();
            return;
        }
        const linha = new Clutter.Timeline({actor: this._ator, duration: duracao});
        linha.connect('new-frame', (_l, ms) => quadro(ms));
        linha.connect('completed', () => {
            if (this._linha === linha)
                this._linha = null;
            fim();
        });
        this._linha = linha;
        linha.start();
    }

    _pararTudo() {
        if (this._linha) {
            const linha = this._linha;
            this._linha = null;
            linha.stop();
        }
        if (this._espera) {
            GLib.source_remove(this._espera);
            this._espera = 0;
        }
        if (this._ator) {
            this._ator.remove_all_transitions();
            this._ator.set_scale(1, 1);
            this._fechar = 0;
        }
    }

    _agendarSumir() {
        if (this._espera)
            GLib.source_remove(this._espera);
        this._espera = GLib.timeout_add(GLib.PRIORITY_DEFAULT, PARADO_MS, () => {
            this._espera = 0;
            this._sumir();
            return GLib.SOURCE_REMOVE;
        });
    }

    _sumir() {
        const ator = this._ator;
        if (!ator || !ator.visible)
            return;
        ator.ease({
            opacity: 0, duration: SUMIR_MS, mode: Clutter.AnimationMode.EASE_IN_QUAD,
            onStopped: terminou => {
                if (terminou) {
                    ator.hide();
                    this._atalho(true);
                }
            },
        });
    }

    /** Anelzinho no ponto do clique: cresce e some (ator à parte, fica onde clicou). */
    _anel([x, y]) {
        const anel = new St.Widget({
            reactive: false, can_focus: false, track_hover: false,
            width: 2 * ANEL_RAIO, height: 2 * ANEL_RAIO,
            x: x - ANEL_RAIO, y: y - ANEL_RAIO,
            style: `border: 2px solid rgba(255,255,255,0.95); border-radius: ${ANEL_RAIO}px;` +
                ' box-shadow: 0 0 3px 0 rgba(0,0,0,0.35);',
            opacity: 235, scale_x: 0.25, scale_y: 0.25,
        });
        anel.set_pivot_point(0.5, 0.5);
        const pai = Main.layoutManager.uiGroup;
        pai.add_child(anel);
        if (this._ator)
            pai.set_child_below_sibling(anel, this._ator);
        this._aneis.add(anel);
        anel.ease({
            scale_x: 1, scale_y: 1, opacity: 0, duration: ANEL_MS,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            onStopped: () => {
                this._aneis.delete(anel);
                anel.destroy();
            },
        });
    }

    _desenhar(area) {
        const cr = area.get_context();
        try {
            this._pintar(cr);
        } catch (e) {
            console.warn(`Atlas: cursor não desenhou: ${e.message}`);
        } finally {
            cr.$dispose();
        }
    }

    _pintar(cr) {
        const [cx, cy] = CENTRO;
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        // sombra suave: a mesma forma, deslocada, com borda esfumada (traços largos e fracos)
        cr.save();
        cr.translate(1.3, 2.6);
        caminhoGota(cr);
        cr.setSourceRGBA(0, 0, 0, 0.045);
        cr.setLineWidth(6);
        cr.strokePreserve();
        cr.setSourceRGBA(0, 0, 0, 0.07);
        cr.setLineWidth(3.2);
        cr.strokePreserve();
        cr.setSourceRGBA(0, 0, 0, 0.16);
        cr.fill();
        cr.restore();

        // corpo: o mesmo degradê de leite do rosto da ilha
        const grad = new Cairo.RadialGradient(cx - 0.14 * R, cy - 0.26 * R, 0,
            cx - 0.04 * R, cy - 0.10 * R, R * 1.25);
        for (const [o, r, g, b] of GRADIENTE)
            grad.addColorStopRGBA(o, r / 255, g / 255, b / 255, 1);
        caminhoGota(cr);
        cr.setSource(grad);
        cr.fillPreserve();
        // contorno bem fraquinho: some no escuro, mas não deixa a gota sumir em fundo branco
        cr.setSourceRGBA(110 / 255, 120 / 255, 145 / 255, 0.55);
        cr.setLineWidth(1);
        cr.stroke();

        // brilho no alto
        cr.setSourceRGBA(1, 1, 1, 0.95);
        cr.arc(cx - 0.42 * R, cy - 0.42 * R, 1.5, 0, 2 * Math.PI);
        cr.fill();

        // bochechas
        cr.setSourceRGBA(1, 160 / 255, 180 / 255, 0.42);
        for (const lado of [-1, 1]) {
            cr.save();
            cr.translate(cx + lado * 0.62 * R, cy + 0.30 * R);
            cr.scale(0.17 * R, 0.10 * R);
            cr.arc(0, 0, 1, 0, 2 * Math.PI);
            cr.restore();
            cr.fill();
        }

        // olhinhos: seguem o movimento; na apertadinha viram "^ ^"
        const [ox, oy] = this._olhar;
        const ew = 0.17 * R, eh = 0.24 * R;
        cr.setSourceRGB(...TINTA);
        for (const lado of [-1, 1]) {
            const ex = cx + lado * 0.36 * R + ox * 0.17 * R;
            const ey = cy - 0.06 * R + oy * 0.14 * R;
            if (this._fechar > 0.55) {
                cr.setLineWidth(1.4);
                cr.setLineCap(Cairo.LineCap.ROUND);
                cr.moveTo(ex - ew, ey + 0.5);
                cr.curveTo(ex - ew * 0.4, ey - eh * 0.9, ex + ew * 0.4, ey - eh * 0.9, ex + ew, ey + 0.5);
                cr.stroke();
                continue;
            }
            const h = eh * (1 - this._fechar * 0.8);
            cr.save();
            cr.translate(ex, ey);
            cr.scale(ew, h);
            cr.arc(0, 0, 1, 0, 2 * Math.PI);
            cr.restore();
            cr.fill();
            // pontinho de luz no olho
            cr.setSourceRGBA(1, 1, 1, 0.95);
            cr.arc(ex + 0.35 * ew, ey - 0.45 * h, 0.85, 0, 2 * Math.PI);
            cr.fill();
            cr.setSourceRGB(...TINTA);
        }
    }
}

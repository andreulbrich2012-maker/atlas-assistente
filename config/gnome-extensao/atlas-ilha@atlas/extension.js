// Atlas — ilha: conta para o Atlas (Qt via XWayland) o que acontece nas janelas do GNOME.
//
// No Wayland o Qt não enxerga nem controla as janelas dos outros apps; quem sabe disso é o
// próprio GNOME Shell. Esta extensão escuta sinais do Mutter (sem polling, CPU zero parada)
// e publica no D-Bus da sessão:
//   nome     com.atlas.Ilha
//   objeto   /com/atlas/Ilha
//
//   Tela cheia (a ilha usa):
//   método   Estado() -> s      JSON {"primario": i, "monitores": [{indice, x, y, largura, altura, tela_cheia}]}
//   sinal    Mudou(s)           o mesmo JSON, sempre que a tela cheia ou os monitores mudam
//
//   Janelas (as ferramentas do executor usam; o id é o get_id() do Mutter, em texto):
//   método   ListarJanelas() -> s        JSON [{id, titulo, app, app_id, classe, monitor, minimizada,
//                                              tela_cheia, maximizada, em_foco, area_de_trabalho}]
//   método   Focar(s id) -> b
//   método   Minimizar(s id) -> b
//   método   Restaurar(s id) -> b         tira do minimizado e foca
//   método   TelaCheia(s id, b liga) -> b
//   método   Maximizar(s id, b liga) -> b
//   método   MoverParaMonitor(s id, i monitor) -> b
//   método   Fechar(s id) -> b            pede para fechar (como clicar no X; o app pode perguntar)
//   método   MinimizarTudo() -> s         JSON com os ids que ELA minimizou (as já minimizadas ficam de fora)
//   método   RestaurarTudo(as ids) -> i   quantas voltaram
//   sinal    JanelasMudaram(s)           JSON de ListarJanelas, no máximo a cada 300 ms
//
//   Mouse do Atlas (cursor.js; só VISUAL: nunca mexe no ponteiro real nem injeta eventos):
//   método   CursorIr(i x, i y, b clicar) -> u   a gotinha vai até (x, y) — coordenadas globais
//                                              da tela, em pixels lógicos — com movimento de mão
//                                              e, se clicar, faz a apertadinha. Devolve a duração
//                                              total em ms (movimento + clique) para o clique de
//                                              verdade esperar. Volta na hora; a animação segue.
//   método   CursorEsconder()                   some já (fade curtinho)
//
//   Print e área de transferência (plugin "controle_pc"; no Wayland só o Shell pode):
//   método   Print(s caminho) -> b               salva um PNG da tela inteira em `caminho`
//   método   LerArea() -> s                      o texto copiado agora (vazio se não é texto)
//   método   CopiarArea(s texto) -> b            põe o texto na área de transferência
//
// Janelas do próprio Atlas (título começando com "Atlas") e janelas fora da barra de tarefas
// (skip_taskbar) não aparecem e não são mexidas.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {CursorAtlas} from './cursor.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const NOME = 'com.atlas.Ilha';
const OBJETO = '/com/atlas/Ilha';
const ESPERA_JANELAS = 300;     // ms de debounce do sinal JanelasMudaram
const INTERFACE = `
<node>
  <interface name="com.atlas.Ilha">
    <method name="Estado">
      <arg type="s" direction="out" name="json"/>
    </method>
    <signal name="Mudou">
      <arg type="s" name="json"/>
    </signal>
    <method name="ListarJanelas">
      <arg type="s" direction="out" name="json"/>
    </method>
    <method name="Focar">
      <arg type="s" direction="in" name="id"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="Minimizar">
      <arg type="s" direction="in" name="id"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="Restaurar">
      <arg type="s" direction="in" name="id"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="TelaCheia">
      <arg type="s" direction="in" name="id"/>
      <arg type="b" direction="in" name="liga"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="Maximizar">
      <arg type="s" direction="in" name="id"/>
      <arg type="b" direction="in" name="liga"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="MoverParaMonitor">
      <arg type="s" direction="in" name="id"/>
      <arg type="i" direction="in" name="monitor"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="Fechar">
      <arg type="s" direction="in" name="id"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="MinimizarTudo">
      <arg type="s" direction="out" name="json"/>
    </method>
    <method name="RestaurarTudo">
      <arg type="as" direction="in" name="ids"/>
      <arg type="i" direction="out" name="quantas"/>
    </method>
    <signal name="JanelasMudaram">
      <arg type="s" name="json"/>
    </signal>
    <method name="CursorIr">
      <arg type="i" direction="in" name="x"/>
      <arg type="i" direction="in" name="y"/>
      <arg type="b" direction="in" name="clicar"/>
      <arg type="u" direction="out" name="duracao_ms"/>
    </method>
    <method name="CursorEsconder"/>
    <method name="Print">
      <arg type="s" direction="in" name="caminho"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="LerArea">
      <arg type="s" direction="out" name="texto"/>
    </method>
    <method name="CopiarArea">
      <arg type="s" direction="in" name="texto"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
  </interface>
</node>`;

// ------------------------------------------------------------------ tela cheia (ilha)
function estadoAtual() {
    const display = global.display;
    const monitores = [];
    for (let i = 0; i < display.get_n_monitors(); i++) {
        const g = display.get_monitor_geometry(i);
        monitores.push({
            indice: i,
            x: g.x,
            y: g.y,
            largura: g.width,
            altura: g.height,
            tela_cheia: display.get_monitor_in_fullscreen(i),
        });
    }
    return {primario: display.get_primary_monitor(), monitores};
}

// ------------------------------------------------------------------ janelas
function daAtlas(janela) {
    return (janela.get_title() ?? '').startsWith('Atlas');
}

/** Janelas normais do usuário, em todas as áreas de trabalho, da mais recente para a mais antiga. */
function janelasDoUsuario() {
    return global.display.get_tab_list(Meta.TabList.NORMAL_ALL, null)
        .filter(j => !j.is_skip_taskbar() && !daAtlas(j));
}

function acharJanela(id) {
    const alvo = String(id);
    return janelasDoUsuario().find(j => String(j.get_id()) === alvo) ?? null;
}

function descrever(janela, rastreador, foco) {
    const app = rastreador.get_window_app(janela);
    const area = janela.get_workspace();
    return {
        id: String(janela.get_id()),
        titulo: janela.get_title() ?? '',
        app: app ? app.get_name() : '',
        app_id: app ? (app.get_id() ?? '') : '',
        classe: janela.get_wm_class() ?? '',
        monitor: janela.get_monitor(),
        minimizada: janela.minimized,
        tela_cheia: janela.is_fullscreen(),
        maximizada: janela.is_maximized(),
        em_foco: janela === foco,
        area_de_trabalho: janela.is_on_all_workspaces() || !area ? -1 : area.index(),
        // x/y: canto da superfície (inclui a sombra do GTK), que é a origem das coordenadas
        // de janela da acessibilidade; visivel: a janela sem a sombra
        ...retangulos(janela),
    };
}

function retangulos(janela) {
    try {
        const b = janela.get_buffer_rect();
        const f = janela.get_frame_rect();
        return {x: b.x, y: b.y, visivel: {x: f.x, y: f.y, largura: f.width, altura: f.height}};
    } catch (e) {
        return {};
    }
}

function listarJanelas() {
    const rastreador = Shell.WindowTracker.get_default();
    const foco = global.display.get_focus_window();
    return janelasDoUsuario().map(j => descrever(j, rastreador, foco));
}

function comJanela(id, acao) {
    const janela = acharJanela(id);
    if (!janela)
        return false;
    try {
        acao(janela);
        return true;
    } catch (e) {
        console.warn(`Atlas: ação na janela ${id} falhou: ${e.message}`);
        return false;
    }
}

function focar(janela) {
    if (janela.minimized)
        janela.unminimize();
    Main.activateWindow(janela, global.get_current_time());
}

class ServicoIlha {
    constructor(cursor) {
        this._cursor = cursor;
    }

    Estado() {
        return JSON.stringify(estadoAtual());
    }

    ListarJanelas() {
        return JSON.stringify(listarJanelas());
    }

    Focar(id) {
        return comJanela(id, focar);
    }

    Minimizar(id) {
        return comJanela(id, j => {
            if (!j.can_minimize())
                throw new Error('não pode minimizar');
            j.minimize();
        });
    }

    Restaurar(id) {
        return comJanela(id, focar);
    }

    TelaCheia(id, liga) {
        return comJanela(id, j => {
            if (liga) {
                focar(j);
                j.make_fullscreen();
            } else {
                j.unmake_fullscreen();
            }
        });
    }

    Maximizar(id, liga) {
        return comJanela(id, j => {
            if (liga) {
                if (!j.can_maximize())
                    throw new Error('não pode maximizar');
                if (j.is_fullscreen())
                    j.unmake_fullscreen();
                focar(j);
                j.maximize();
            } else {
                j.unmaximize();
            }
        });
    }

    MoverParaMonitor(id, monitor) {
        if (monitor < 0 || monitor >= global.display.get_n_monitors())
            return false;
        return comJanela(id, j => j.move_to_monitor(monitor));
    }

    Fechar(id) {
        return comJanela(id, j => j.delete(global.get_current_time()));
    }

    MinimizarTudo() {
        const minimizadas = [];
        for (const j of janelasDoUsuario()) {
            if (j.minimized || !j.can_minimize())
                continue;
            try {
                j.minimize();
                minimizadas.push(String(j.get_id()));
            } catch (e) {
                console.warn(`Atlas: não minimizei ${j.get_id()}: ${e.message}`);
            }
        }
        return JSON.stringify(minimizadas);
    }

    RestaurarTudo(ids) {
        const alvos = new Set((ids ?? []).map(String));
        // da mais antiga para a mais recente: a última restaurada fica na frente
        const janelas = janelasDoUsuario().filter(j => alvos.has(String(j.get_id()))).reverse();
        let quantas = 0;
        for (const j of janelas) {
            try {
                if (j.minimized)
                    j.unminimize();
                quantas++;
            } catch (e) {
                console.warn(`Atlas: não restaurei ${j.get_id()}: ${e.message}`);
            }
        }
        if (janelas.length > 0)
            Main.activateWindow(janelas[janelas.length - 1], global.get_current_time());
        return quantas;
    }

    CursorIr(x, y, clicar) {
        try {
            return Math.max(0, Math.round(this._cursor.ir(x, y, clicar)));
        } catch (e) {
            console.warn(`Atlas: cursor não foi até ${x},${y}: ${e.message}`);
            return 0;
        }
    }

    CursorEsconder() {
        try {
            this._cursor.esconder();
        } catch (e) {
            console.warn(`Atlas: cursor não escondeu: ${e.message}`);
        }
    }

    // ---------------------------------------------------------- print e área de transferência
    PrintAsync([caminho], invocation) {
        const responder = ok => invocation.return_value(new GLib.Variant('(b)', [ok]));
        try {
            const arquivo = Gio.File.new_for_path(caminho);
            const saida = arquivo.replace(null, false, Gio.FileCreateFlags.PRIVATE, null);
            const shooter = new Shell.Screenshot();
            shooter.screenshot(false, saida, (obj, res) => {
                let ok = false;
                try {
                    obj.screenshot_finish(res);
                    ok = true;
                } catch (e) {
                    console.warn(`Atlas: print falhou: ${e.message}`);
                }
                try {
                    saida.close(null);
                } catch (e) {
                    ok = false;
                }
                responder(ok);
            });
        } catch (e) {
            console.warn(`Atlas: print não começou: ${e.message}`);
            responder(false);
        }
    }

    LerAreaAsync(_params, invocation) {
        try {
            St.Clipboard.get_default().get_text(St.ClipboardType.CLIPBOARD, (_c, texto) =>
                invocation.return_value(new GLib.Variant('(s)', [texto ?? ''])));
        } catch (e) {
            console.warn(`Atlas: não li a área de transferência: ${e.message}`);
            invocation.return_value(new GLib.Variant('(s)', ['']));
        }
    }

    CopiarArea(texto) {
        try {
            St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, texto);
            return true;
        } catch (e) {
            console.warn(`Atlas: não copiei: ${e.message}`);
            return false;
        }
    }
}

export default class AtlasIlha extends Extension {
    enable() {
        this._cursor = new CursorAtlas();
        this._servico = new ServicoIlha(this._cursor);
        this._dbus = Gio.DBusExportedObject.wrapJSObject(INTERFACE, this._servico);
        this._dbus.export(Gio.DBus.session, OBJETO);
        this._dono = Gio.bus_own_name_on_connection(
            Gio.DBus.session, NOME, Gio.BusNameOwnerFlags.NONE, null, null);
        this._ultimo = '';
        this._ultimoJanelas = '';
        this._esperaJanelas = 0;
        this._ligacoes = [];

        const ligar = (objeto, sinal, funcao) =>
            this._ligacoes.push([objeto, objeto.connect(sinal, funcao)]);
        const tudo = () => {
            this._avisar();
            this._avisarJanelas();
        };
        ligar(global.display, 'in-fullscreen-changed', tudo);
        ligar(Main.layoutManager, 'monitors-changed', tudo);
        // janelas: abrir, fechar, minimizar, mudar de tamanho, trocar o foco, trocar de monitor
        const janelas = () => this._avisarJanelas();
        ligar(global.display, 'window-created', janelas);
        ligar(global.display, 'notify::focus-window', janelas);
        ligar(global.display, 'window-entered-monitor', janelas);
        for (const sinal of ['map', 'destroy', 'minimize', 'unminimize', 'size-changed'])
            ligar(global.window_manager, sinal, janelas);
    }

    disable() {
        for (const [objeto, id] of this._ligacoes ?? [])
            objeto.disconnect(id);
        this._ligacoes = [];
        if (this._esperaJanelas) {
            GLib.source_remove(this._esperaJanelas);
            this._esperaJanelas = 0;
        }
        if (this._dono) {
            Gio.bus_unown_name(this._dono);
            this._dono = 0;
        }
        if (this._dbus) {
            this._dbus.unexport();
            this._dbus = null;
        }
        this._servico = null;
        this._cursor?.destruir();
        this._cursor = null;
    }

    _avisar() {
        if (!this._dbus)
            return;
        const json = JSON.stringify(estadoAtual());
        if (json === this._ultimo)
            return;
        this._ultimo = json;
        this._dbus.emit_signal('Mudou', new GLib.Variant('(s)', [json]));
    }

    /** Junta várias mudanças seguidas num aviso só, 300 ms depois da primeira. */
    _avisarJanelas() {
        if (!this._dbus || this._esperaJanelas)
            return;
        this._esperaJanelas = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ESPERA_JANELAS, () => {
            this._esperaJanelas = 0;
            if (this._dbus) {
                const json = JSON.stringify(listarJanelas());
                if (json !== this._ultimoJanelas) {
                    this._ultimoJanelas = json;
                    this._dbus.emit_signal('JanelasMudaram', new GLib.Variant('(s)', [json]));
                }
            }
            return GLib.SOURCE_REMOVE;
        });
    }
}

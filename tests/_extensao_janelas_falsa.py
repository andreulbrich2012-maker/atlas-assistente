"""Extensão do GNOME FALSA para os testes das janelas (roda com o python3 do sistema, que tem gi).

Lê a interface D-Bus de verdade do extension.js (então as assinaturas são as mesmas) e
publica com.atlas.Ilha num barramento privado, com janelas inventadas em memória.
Nada aqui toca nas janelas reais.

    python3 _extensao_janelas_falsa.py ENDERECO JANELAS.json [--antiga]

--antiga: só o método Estado (como a versão 1 da extensão, antes das janelas).
Escreve "pronto" na saída quando o nome foi pego.
"""
import json
import re
import sys
import warnings
from pathlib import Path

from gi.repository import Gio, GLib

warnings.filterwarnings("ignore", category=DeprecationWarning)

RAIZ = Path(__file__).resolve().parent.parent
EXTENSAO = RAIZ / "config/gnome-extensao/atlas-ilha@atlas/extension.js"

MONITORES = {"primario": 0, "monitores": [
    {"indice": 0, "x": 1920, "y": 0, "largura": 1920, "altura": 1080, "tela_cheia": False},
    {"indice": 1, "x": 0, "y": 0, "largura": 1920, "altura": 1080, "tela_cheia": False},
]}


def interface(antiga: bool) -> Gio.DBusInterfaceInfo:
    xml = re.search(r"const INTERFACE = `(.*?)`;", EXTENSAO.read_text(), re.S).group(1)
    if antiga:
        xml = """<node><interface name="com.atlas.Ilha">
            <method name="Estado"><arg type="s" direction="out" name="json"/></method>
            <signal name="Mudou"><arg type="s" name="json"/></signal></interface></node>"""
    return Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0]


class Falsa:
    def __init__(self, janelas):
        self.janelas = janelas
        self.cursor = []        # pedidos ao mouse do Atlas (CursorIr / CursorEsconder)

    def achar(self, id_):
        return next((j for j in self.janelas if j["id"] == id_), None)

    def focar(self, j):
        for o in self.janelas:
            o["em_foco"] = False
        j["minimizada"] = False
        j["em_foco"] = True

    def chamar(self, metodo, args):
        if metodo == "CursorIr":
            # o mouse do Atlas: só guarda o pedido; a duração imita a de verdade (Fitts + clique)
            x, y, clicar = args
            self.cursor.append([x, y, bool(clicar)])
            return GLib.Variant("(u)", [600 + (220 if clicar else 0)])
        if metodo == "CursorEsconder":
            self.cursor.append(["esconder"])
            return GLib.Variant("()", ())
        if metodo == "Estado":
            return GLib.Variant("(s)", [json.dumps(MONITORES)])
        if metodo == "ListarJanelas":
            return GLib.Variant("(s)", [json.dumps(self.janelas, ensure_ascii=False)])
        if metodo == "MinimizarTudo":
            ids = [j["id"] for j in self.janelas if not j["minimizada"]]
            for j in self.janelas:
                j["minimizada"] = True
                j["em_foco"] = False
            return GLib.Variant("(s)", [json.dumps(ids)])
        if metodo == "RestaurarTudo":
            n = 0
            for id_ in args[0]:
                j = self.achar(id_)
                if j:
                    j["minimizada"] = False
                    n += 1
            return GLib.Variant("(i)", [n])
        j = self.achar(args[0])
        if j is None:
            return GLib.Variant("(b)", [False])
        if metodo in ("Focar", "Restaurar"):
            self.focar(j)
        elif metodo == "Minimizar":
            j["minimizada"] = True
            j["em_foco"] = False
        elif metodo == "TelaCheia":
            j["tela_cheia"] = bool(args[1])
            if args[1]:
                self.focar(j)
        elif metodo == "Maximizar":
            j["maximizada"] = bool(args[1])
            if args[1]:
                j["tela_cheia"] = False
                self.focar(j)
        elif metodo == "MoverParaMonitor":
            j["monitor"] = int(args[1])
        elif metodo == "Fechar":
            self.janelas.remove(j)
        return GLib.Variant("(b)", [True])


def main():
    endereco, arquivo = sys.argv[1], sys.argv[2]
    antiga = "--antiga" in sys.argv
    falsa = Falsa(json.loads(Path(arquivo).read_text()))
    con = Gio.DBusConnection.new_for_address_sync(
        endereco, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
        | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)

    def ao_chamar(_con, _remetente, _objeto, _iface, metodo, parametros, invocacao):
        invocacao.return_value(falsa.chamar(metodo, parametros.unpack()))

    con.register_object("/com/atlas/Ilha", interface(antiga), ao_chamar, None, None)
    laco = GLib.MainLoop()

    def pegou(*_):
        print("pronto", flush=True)

    Gio.bus_own_name_on_connection(con, "com.atlas.Ilha", Gio.BusNameOwnerFlags.NONE, pegou, None)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 15, lambda: laco.quit() or False)
    laco.run()


if __name__ == "__main__":
    main()

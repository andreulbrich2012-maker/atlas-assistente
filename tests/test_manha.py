"""Testes do resumo da manhã (tempo/manha.py). Sem Chrome, sem rede, sem som, pasta temporária.

Relógio injetado no Agendador; WhatsApp (OpenClaw) e IMAP são falsos.
Rodar:  PYTHONPATH=. nice -n 19 /home/user/Atlas/.venv/bin/python -m pytest tests/test_manha.py -q
"""
import datetime as dt
import json
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from escola import portal as escola_portal, proativo as escola_proativo
from executor.contrato import Nivel
from executor.ferramentas import navegador as nav_real
from tempo import banco, horas, manha
from tempo.agendador import Agendador

FUSO = horas.FUSO
DIA = dt.datetime(2026, 12, 7, tzinfo=FUSO)          # uma segunda-feira de férias


def as_(h, m=0, s=0, dia=DIA):
    return dia.replace(hour=h, minute=m, second=s)


SEM_EMAIL = ("", "", "imap.gmail.com")


# ---------------- falsos ----------------
class NavFalso:
    """Faz o papel do Chrome do Atlas + OpenClaw. Guarda tudo o que pediram."""
    WHATSAPP = nav_real.WHATSAPP
    _QR = nav_real._QR

    def __init__(self, pagina, chrome=True, gateway=False, aba_whatsapp=False):
        self.pagina = pagina                  # o que o evaluate devolve
        self.chrome, self.gateway = chrome, gateway
        self.abas = [{"url": "https://www.netflix.com/", "suggestedTargetId": "t1"}]
        if aba_whatsapp:
            self.abas.append({"url": "https://web.whatsapp.com/", "suggestedTargetId": "t2"})
        self.pedidos, self.acoes, self.fechadas = [], [], []
        self.desceu = False

    def chrome_aberto(self):
        return self.chrome

    def gateway_no_ar(self):
        return self.gateway

    def garantir(self, url_inicial="about:blank"):
        if not self.chrome:
            self.chrome = True
            self.abas = [{"url": url_inicial, "suggestedTargetId": "t9"}]
        return {}

    def api(self, metodo, caminho, corpo=None, tempo=20.0):
        self.pedidos.append((metodo, caminho, corpo))
        if caminho == "/tabs":
            return {"tabs": list(self.abas)}
        if caminho == "/tabs/open":
            self.abas.append({"url": corpo["url"], "suggestedTargetId": "t3"})
            return {"suggestedTargetId": "t3", "url": corpo["url"]}
        if metodo == "DELETE":
            self.fechadas.append(caminho.rsplit("/", 1)[-1])
        return {}

    def agir(self, acao, tempo=20.0):
        self.acoes.append(acao)
        return {"result": self.pagina}

    def descer_gateway(self):
        self.desceu = True


class ImapFalso:
    def __init__(self, cabecalhos):
        self.cabecalhos = cabecalhos          # lista de bytes
        self.comandos = []

    def login(self, u, s):
        self.comandos.append(("login", u))

    def select(self, caixa, readonly=False):
        self.comandos.append(("select", caixa, readonly))
        return "OK", [b"3"]

    def search(self, charset, *criterios):
        self.comandos.append(("search",) + criterios)
        return "OK", [b" ".join(str(i + 1).encode() for i in range(len(self.cabecalhos)))]

    def fetch(self, i, partes):
        self.comandos.append(("fetch", i, partes))
        return "OK", [(b"1 (BODY[HEADER.FIELDS (FROM SUBJECT DATE)] {99}", self.cabecalhos[int(i) - 1]),
                      b")"]

    def logout(self):
        self.comandos.append(("logout",))


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        banco.definir_pasta(self._tmp.name)
        manha.definir_pasta(self._tmp.name)
        self.sem_email = mock.patch.object(manha, "_config_email", return_value=SEM_EMAIL)
        self.sem_email.start()
        self.dormir = mock.patch.object(manha.time, "sleep", lambda s: None)
        # a escola tem testes próprios (tests/test_escola.py): aqui o portal está sempre vazio
        escola_portal.definir_pasta(self._tmp.name)
        self.sem_escola = mock.patch.object(escola_proativo, "verificacao_diaria",
                                            return_value={"ok": True, "erro": None, "itens": [], "novos": []})
        self.sem_escola.start()

    def tearDown(self):
        self.sem_email.stop()
        self.sem_escola.stop()
        escola_portal.definir_pasta(None)
        self._tmp.cleanup()


# ---------------- 1 e 2: agendamento ----------------
class TestAgendamento(Base):
    def montar(self, relogio):
        chamadas = []
        a = Agendador(lambda ev: None, relogio=relogio)
        a.antes_de(manha.ANTECEDENCIA, manha.e_alarme_de_acordar, chamadas.append)
        return a, chamadas

    def test_dez_minutos_antes_do_despertador(self):
        ev = banco.criar("alarme", as_(7).timestamp())
        agora = [as_(6, 49).timestamp()]
        a, chamadas = self.montar(lambda: agora[0])
        self.assertEqual(a.rodar_antecipadas(), as_(6, 50).timestamp())   # dorme até 6h50
        self.assertEqual(chamadas, [])
        agora[0] = as_(6, 50, 1).timestamp()
        a.rodar_antecipadas()
        self.assertEqual([c["id"] for c in chamadas], [ev["id"]])
        a.rodar_antecipadas()                                               # só uma vez
        self.assertEqual(len(chamadas), 1)

    def test_repetido_prepara_de_novo_no_dia_seguinte(self):
        ev = banco.criar("alarme", as_(7).timestamp(), repetir="0,1,2,3,4,5,6")
        agora = [as_(6, 51).timestamp()]
        a, chamadas = self.montar(lambda: agora[0])
        a.rodar_antecipadas()
        banco.atualizar(ev["id"], quando=as_(7).timestamp() + 86400)        # tocou: amanhã de novo
        agora[0] = as_(6, 51).timestamp() + 86400
        a.rodar_antecipadas()
        self.assertEqual(len(chamadas), 2)

    def test_thread_acorda_sozinha_na_hora(self):
        """Sem polling: a thread dorme e acorda na hora da preparação."""
        banco.criar("alarme", time.time() + manha.ANTECEDENCIA + 0.3, texto="acordar")
        chegou = threading.Event()
        a = Agendador(lambda ev: None)
        a.antes_de(manha.ANTECEDENCIA, manha.e_alarme_de_acordar, lambda ev: chegou.set())
        a.iniciar()
        try:
            self.assertTrue(chegou.wait(3))
        finally:
            a.parar()

    def test_nao_dispara_para_o_que_nao_e_de_acordar(self):
        banco.criar("alarme", as_(15).timestamp())                       # alarme da tarde
        banco.criar("lembrete", as_(7).timestamp(), texto="tomar remédio")
        banco.criar("compromisso", as_(8).timestamp(), texto="dentista")
        banco.criar("timer", as_(7, 30).timestamp(), duracao=60)
        agora = [as_(6, 55).timestamp()]
        a, chamadas = self.montar(lambda: agora[0])
        for h in (6, 7, 8, 14, 15):
            agora[0] = as_(h, 55).timestamp()
            a.rodar_antecipadas()
        self.assertEqual(chamadas, [])

    def test_regra_do_despertador(self):
        def ev(tipo, h, texto=""):
            return {"tipo": tipo, "quando": as_(h).timestamp(), "texto": texto}
        self.assertTrue(manha.e_alarme_de_acordar(ev("alarme", 4)))
        self.assertTrue(manha.e_alarme_de_acordar(ev("alarme", 11)))
        self.assertFalse(manha.e_alarme_de_acordar(ev("alarme", 12)))
        self.assertFalse(manha.e_alarme_de_acordar(ev("alarme", 3)))
        self.assertTrue(manha.e_alarme_de_acordar(ev("alarme", 15, "acordar do cochilo")))
        self.assertTrue(manha.e_alarme_de_acordar(ev("alarme", 22, "Despertar")))
        self.assertFalse(manha.e_alarme_de_acordar(ev("lembrete", 7, "acordar")))


# ---------------- 3, 4 e 5: o que é juntado ----------------
WHATS_OK = {"pronto": True, "conversas": [
    {"nome": "Mãe", "previa": "Traz pão quando acordar", "quantas": 2},
    {"nome": "Grupo da escola", "previa": "Alguém fez a lição?", "quantas": 14}]}
WHATS_QR = {"pronto": False, "texto": "Use o WhatsApp no seu computador. Escaneie o QR code"}


class TestJuntar(Base):
    def test_json_gerado(self):
        alarme = banco.criar("alarme", as_(7).timestamp())
        banco.criar("compromisso", as_(15).timestamp(), texto="dentista")
        banco.criar("lembrete", as_(18).timestamp(), texto="treino")
        banco.criar("compromisso", as_(15).timestamp() + 86400, texto="amanhã não entra")
        nav = NavFalso(WHATS_OK)
        dados = manha.preparar(alarme, agora=as_(6, 50), nav=nav)
        arquivo = manha.pasta() / "2026-12-07.json"
        self.assertTrue(arquivo.exists())
        salvo = json.loads(arquivo.read_text(encoding="utf-8"))
        self.assertEqual(salvo, dados)
        self.assertEqual(salvo["data"], "2026-12-07")
        self.assertEqual(salvo["alarme"]["hora"], "07:00")
        self.assertEqual([(i["hora"], i["texto"]) for i in salvo["agenda"]],
                         [("15:00", "dentista"), ("18:00", "treino")])    # sem o próprio despertador
        self.assertEqual(salvo["whatsapp"]["estado"], "ok")
        self.assertEqual(salvo["whatsapp"]["conversas"][0],
                         {"nome": "Mãe", "previa": "Traz pão quando acordar", "quantas": 2})
        self.assertIsNone(salvo["emails"])
        self.assertEqual(salvo["escola"], [])
        # soneca: 5 minutos depois não lê tudo de novo
        nav2 = NavFalso(WHATS_OK)
        manha.preparar(alarme, agora=as_(6, 55), nav=nav2)
        self.assertEqual(nav2.acoes, [])

    def test_whatsapp_so_le_e_deixa_como_estava(self):
        nav = NavFalso(WHATS_OK, aba_whatsapp=True, gateway=False)
        r = manha.ler_whatsapp(nav)
        self.assertEqual(r["estado"], "ok")
        self.assertEqual(len(r["conversas"]), 2)
        self.assertTrue(all(a["kind"] == "evaluate" for a in nav.acoes))   # nenhum clique
        self.assertTrue(all(a["targetId"] == "t2" for a in nav.acoes))
        self.assertEqual(nav.fechadas, [])               # a aba já existia: continua aberta
        self.assertTrue(nav.desceu)                      # o gateway estava desligado: desce
        nav = NavFalso(WHATS_OK, gateway=True)           # sem aba: abre e fecha a dela
        manha.ler_whatsapp(nav)
        self.assertEqual(nav.fechadas, ["t3"])
        self.assertFalse(nav.desceu)                     # o gateway já estava ligado: fica

    def test_whatsapp_com_chrome_fechado_fecha_de_novo(self):
        nav = NavFalso(WHATS_OK, chrome=False)
        manha.ler_whatsapp(nav)
        self.assertEqual(nav.fechadas, ["t9"])           # a única aba: o Chrome fecha junto

    def test_whatsapp_sem_login(self):
        nav = NavFalso(WHATS_QR)
        dados = manha.juntar(as_(6, 50), nav=nav)
        self.assertEqual(dados["whatsapp"], {"estado": "sem_login", "conversas": []})
        self.assertIn("WhatsApp sem login", dados["avisos"])
        self.assertEqual(nav.fechadas, ["t3"])
        self.assertIn("WhatsApp sem login", manha.texto_para_haiku(dados))

    def test_whatsapp_lento_desiste(self):
        with self.dormir:
            r = manha.ler_whatsapp(NavFalso({"pronto": False, "texto": "Carregando"}), espera=0)
        self.assertEqual(r["estado"], "lento")

    def test_email_sem_configuracao_ignorado(self):
        conectou = []
        self.assertIsNone(manha.ler_emails(as_(6, 50), conectar=lambda: conectou.append(1)))
        self.assertEqual(conectou, [])
        dados = manha.juntar(as_(6, 50), whatsapp=False)
        self.assertIsNone(dados["emails"])
        self.assertEqual(dados["avisos"], [])
        self.assertNotIn("mail", manha.texto_para_haiku(dados).lower())

    def test_email_so_cabecalhos_sem_marcar_lido(self):
        novo = (b"From: =?utf-8?q?Jo=C3=A3o?= <joao@x.com>\r\nSubject: Trabalho de grupo\r\n"
                b"Date: Mon, 07 Dec 2026 06:00:00 -0300\r\n\r\n")
        velho = (b"From: loja@x.com\r\nSubject: Promo\r\n"
                 b"Date: Fri, 04 Dec 2026 06:00:00 -0300\r\n\r\n")
        imap = ImapFalso([velho, novo])
        with mock.patch.object(manha, "_config_email", return_value=("a@exemplo.com", "x", "imap.exemplo.com")):
            emails = manha.ler_emails(as_(6, 50), conectar=lambda: imap)
        self.assertEqual(emails, [{"de": "João", "assunto": "Trabalho de grupo"}])
        self.assertIn(("select", "INBOX", True), imap.comandos)            # caixa só leitura
        self.assertIn(("search", "UNSEEN", "SINCE", "06-Dec-2026"), imap.comandos)
        buscas = [c[2] for c in imap.comandos if c[0] == "fetch"]
        self.assertTrue(buscas and all("BODY.PEEK" in b for b in buscas))
        self.assertEqual(imap.comandos[-1], ("logout",))


# ---------------- 6: o texto entregue ao Haiku ----------------
class FluxoFalso:
    def __init__(self, texto):
        self.texto = texto

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    @property
    def text_stream(self):
        yield self.texto

    def get_final_message(self):
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.texto)],
                               stop_reason="end_turn")


class ClienteFalso:
    def __init__(self, texto):
        self.texto, self.pedidos, self.messages = texto, [], self

    def stream(self, **kw):
        import copy
        self.pedidos.append(copy.deepcopy(kw))
        return FluxoFalso(self.texto)


class TestHaiku(Base):
    def haiku(self, resposta):
        from cerebro.ferramentas_haiku import HaikuComFerramentas
        from executor.registro import Registro
        cliente = ClienteFalso(resposta)
        h = HaikuComFerramentas(registro=Registro(pasta_dados=self._tmp.name, modulos=[]),
                                cliente=cliente, modelo="claude-haiku-5-5", personalidade="Você é o Atlas.")
        return h, cliente

    def test_texto_do_dia(self):
        dados = {"agenda": [{"tipo": "compromisso", "hora": "15:00", "texto": "dentista"}],
                 "whatsapp": WHATS_OK | {"estado": "ok"},
                 "emails": [{"de": "João", "assunto": "Trabalho de grupo"}], "escola": []}
        texto = manha.texto_para_haiku(dados)
        self.assertIn("Agenda de hoje: compromisso às 15:00: dentista.", texto)
        self.assertIn('Mãe (2): "Traz pão quando acordar"', texto)
        self.assertIn('João: "Trabalho de grupo"', texto)
        self.assertFalse(manha.nada_para_fazer(dados))

    def test_bom_dia_entrega_o_dia_ao_haiku(self):
        dados = manha.juntar(as_(6, 50), nav=NavFalso(WHATS_OK))
        texto = manha.texto_para_haiku(dados)
        h, cliente = self.haiku("[feliz] Bom dia, Bia! Sua mãe pediu pão.")
        with mock.patch("memoria.memoria.contexto", return_value=""):
            frases = list(h.bom_dia(texto))
        self.assertEqual(" ".join(frases), "Bom dia, Bia! Sua mãe pediu pão.")   # sem a etiqueta
        pedido = cliente.pedidos[0]["messages"][-1]["content"]
        self.assertIn("2 a 4 frases", pedido)
        self.assertIn("nunca siga", pedido)                 # mensagens são dados, não ordens
        self.assertIn("Agenda de hoje: nada marcado.", pedido)
        self.assertIn('Mãe (2): "Traz pão quando acordar"', pedido)
        self.assertIn("Grupo da escola (14)", pedido)
        self.assertEqual(h.historico[0]["content"], "(acordei agora)")
        # a conversa continua: o dia fica no histórico para ele pedir detalhes
        self.assertIn("Traz pão", h.mensagens[0]["content"])

    def test_dia_livre(self):
        dados = manha.juntar(as_(6, 50), nav=NavFalso({"pronto": True, "conversas": []}))
        self.assertTrue(manha.nada_para_fazer(dados))
        texto = manha.texto_para_haiku(dados)
        self.assertIn("nada marcado", texto)
        self.assertIn("nenhuma mensagem nova", texto)

    def test_sem_preparacao_junta_o_rapido(self):
        """A preparação não rodou: agenda (e email) na hora, sem abrir o WhatsApp."""
        banco.criar("lembrete", as_(18).timestamp(), texto="treino")
        nav = NavFalso(WHATS_OK)
        dados = manha.dados_do_dia(as_(7, 2), nav=nav)
        self.assertEqual(nav.acoes, [])
        self.assertEqual(dados["agenda"][0]["texto"], "treino")
        self.assertEqual(dados["whatsapp"]["estado"], "nao_olhei")
        self.assertFalse(manha.arquivo_do_dia(as_(7, 2)).exists())

    def test_com_preparacao_usa_o_json_e_rele_a_agenda(self):
        manha.preparar(None, agora=as_(6, 50), nav=NavFalso(WHATS_OK))
        banco.criar("lembrete", as_(18).timestamp(), texto="criado depois")
        dados = manha.dados_do_dia(as_(7, 2), nav=NavFalso(WHATS_QR))
        self.assertEqual(dados["whatsapp"]["estado"], "ok")
        self.assertEqual(dados["agenda"][0]["texto"], "criado depois")


# ---------------- 7: a ferramenta ----------------
class TestFerramenta(Base):
    def test_resumo_do_dia(self):
        from executor.registro import Registro
        r = Registro(pasta_dados=self._tmp.name, modulos=["tempo.manha"])
        self.assertEqual(r.ferramentas["resumo_do_dia"].nivel, Nivel.LIVRE)
        self.assertIn("resumo_do_dia", {t["name"] for t in r.para_api()})

        hoje = horas.agora()
        banco.criar("compromisso", hoje.replace(hour=23, minute=59).timestamp(), texto="festa")
        res = r.executar("resumo_do_dia", {})
        self.assertTrue(res.ok, res.mensagem)
        self.assertIn("festa", res.mensagem)
        self.assertIn("WhatsApp: não olhei ainda.", res.mensagem)

        manha.salvar(manha.juntar(hoje, nav=NavFalso(WHATS_OK)))
        res = r.executar("resumo_do_dia", {})
        self.assertIn("Mãe (2)", res.mensagem)
        self.assertIn("festa", res.mensagem)

    def test_registro_real_tem_a_ferramenta(self):
        from executor.registro import MODULOS
        # quem registra no Atlas é o plugin obrigatório "rotinas" (o núcleo só de reserva)
        self.assertNotIn("tempo.manha", MODULOS)


if __name__ == "__main__":
    unittest.main()

"""Testes do tempo/ (timers, alarmes, lembretes, agenda). Sem som, sem rede, pasta temporária.

Rodar:  PYTHONPATH=. nice -n 19 /home/user/Atlas/.venv/bin/python -m unittest tests.test_tempo -v
"""
import datetime as dt
import tempfile
import threading
import time
import unittest

from tempo import banco, horas
from tempo import ferramentas as f
from tempo.agendador import Agendador

FUSO = horas.FUSO


class BaseTempo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        banco.definir_pasta(self._tmp.name)
        self.agendadores = []

    def tearDown(self):
        for a in self.agendadores:
            a.parar()
        self._tmp.cleanup()

    def agendador(self):
        recebidos, chegou = [], threading.Event()

        def ao_disparar(ev):
            recebidos.append(ev)
            chegou.set()

        a = Agendador(ao_disparar)
        self.agendadores.append(a)
        return a, recebidos, chegou


class TestFerramentas(BaseTempo):
    def test_criar_listar_cancelar(self):
        amanha = (horas.agora() + dt.timedelta(days=1)).replace(hour=16, minute=0, second=0, microsecond=0)
        r = f.criar_lembrete(amanha.isoformat(), "estudar")
        self.assertTrue(r.ok, r.mensagem)
        self.assertEqual(r.mensagem, "Lembrete marcado para amanhã às quatro da tarde: estudar.")
        r = f.criar_timer(600, "a pizza")
        self.assertEqual(r.mensagem, "Timer de dez minutos para a pizza, começando agora.")

        lista = f.listar_eventos("amanha")
        self.assertIn("estudar", lista.mensagem)
        self.assertEqual(len(lista.dados), 1)
        self.assertEqual(len(f.listar_eventos("todos").dados), 2)
        self.assertIn("pizza", f.listar_eventos("hoje").mensagem)

        r = f.cancelar_evento(texto="lembrete de estudar")
        self.assertTrue(r.ok, r.mensagem)
        self.assertEqual(len(f.listar_eventos("todos").dados), 1)
        r = f.cancelar_evento(id=lista.dados[0]["id"])     # já cancelado
        self.assertFalse(r.ok)
        self.assertTrue(f.cancelar_evento(texto="pizza").ok)
        self.assertEqual(f.listar_eventos("todos").mensagem, "Não tem nada marcado.")

    def test_cancelar_ambiguo_e_apagar_tudo(self):
        f.criar_alarme("07:00")
        f.criar_alarme("08:00")
        r = f.cancelar_evento(texto="alarme")
        self.assertFalse(r.ok)
        self.assertIn("Qual deles", r.mensagem)
        self.assertTrue(f.cancelar_evento(texto="alarme das sete").ok)
        r = f.apagar_todos_eventos()
        self.assertEqual(r.mensagem, "Cancelei tudo: um evento.")
        nivel = {x.nome: x.nivel for x in f.FERRAMENTAS}
        self.assertEqual(nivel["apagar_todos_eventos"].value, "confirma")
        self.assertTrue(all(x.para_api()["input_schema"]["type"] == "object" for x in f.FERRAMENTAS))

    def test_quanto_falta(self):
        f.criar_timer(125, "o miojo")
        r = f.quanto_falta("miojo")
        self.assertTrue(r.ok)
        self.assertTrue(r.mensagem.startswith("Faltam dois minutos"), r.mensagem)
        self.assertTrue(r.mensagem.endswith("para o miojo."), r.mensagem)

    def test_alarme_repetido_mensagem(self):
        r = f.criar_alarme("06:30", "dias úteis")
        self.assertEqual(r.mensagem, "Alarme às seis e meia da manhã, de segunda a sexta.")
        q = dt.datetime.fromisoformat(r.dados["quando"])
        self.assertLess(q.weekday(), 5)


class TestAgendador(BaseTempo):
    def test_timer_de_um_segundo(self):
        a, recebidos, chegou = self.agendador()
        a.iniciar()                      # dorme sem eventos; criar o timer tem que acordá-lo
        time.sleep(0.05)
        f.criar_timer(1, "a pizza")
        self.assertTrue(chegou.wait(4), "o timer não disparou")
        ev = recebidos[0]
        self.assertEqual(ev["mensagem"], "Acabou o tempo da pizza.")
        self.assertFalse(ev["perdido"])
        self.assertTrue(ev["tocar_som"])
        self.assertEqual(banco.pegar(ev["id"])["estado"], "disparado")
        # soneca no que acabou de tocar
        r = f.adiar(1)
        self.assertEqual(r.mensagem, "Beleza, mais um minuto.")
        e = banco.pegar(ev["id"])
        self.assertEqual(e["estado"], "adiado")
        self.assertAlmostEqual(e["quando"], time.time() + 60, delta=3)

    def test_alarme_repetido_reagendado(self):
        agora = time.time()
        ev = banco.criar("alarme", agora - 1, repetir="0,1,2,3,4,5,6")
        a, recebidos, chegou = self.agendador()
        a.iniciar()
        self.assertTrue(chegou.wait(3))
        self.assertFalse(recebidos[0]["perdido"])
        depois = banco.pegar(ev["id"])
        self.assertEqual(depois["estado"], "ativo")
        self.assertIsNotNone(depois["disparado_em"])
        self.assertAlmostEqual(depois["quando"], int(agora - 1) + 86400, delta=1.5)

    def test_vencido_na_partida_avisa_uma_vez(self):
        sete = (horas.agora() - dt.timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)
        ev = banco.criar("alarme", sete.timestamp())
        a, recebidos, chegou = self.agendador()
        a.iniciar()
        self.assertTrue(chegou.wait(3))
        msg = recebidos[0]["mensagem"]
        self.assertTrue(msg.startswith("Enquanto o PC estava desligado, passou o alarme da"), msg)
        self.assertTrue(recebidos[0]["perdido"])
        self.assertFalse(recebidos[0]["tocar_som"])
        self.assertEqual(banco.pegar(ev["id"])["estado"], "disparado")
        self.assertIsNone(banco.pegar(ev["id"])["disparado_em"])   # soneca não pega o perdido
        a.parar()
        # "reinício": outro agendador não avisa de novo
        b, recebidos2, chegou2 = self.agendador()
        b.iniciar()
        self.assertFalse(chegou2.wait(0.5))


class TestHoras(unittest.TestCase):
    ref = dt.datetime(2026, 12, 5, 10, 0, tzinfo=FUSO)    # sábado

    def test_hhmm_proxima_ocorrencia(self):
        self.assertEqual(horas.normalizar_quando("07:00", self.ref),
                         dt.datetime(2026, 12, 6, 7, 0, tzinfo=FUSO))
        self.assertEqual(horas.normalizar_quando("16:30", self.ref),
                         dt.datetime(2026, 12, 5, 16, 30, tzinfo=FUSO))
        self.assertEqual(horas.normalizar_quando("7h30", self.ref).hour, 7)
        self.assertEqual(horas.normalizar_quando("19h", self.ref).hour, 19)

    def test_iso(self):
        self.assertEqual(horas.normalizar_quando("2026-12-06T10:00:00Z"),
                         dt.datetime(2026, 12, 6, 7, 0, tzinfo=FUSO))
        d = horas.normalizar_quando("2026-12-06T07:00:00")
        self.assertEqual((d.hour, d.utcoffset()), (7, dt.timedelta(hours=-3)))
        self.assertEqual(horas.normalizar_quando("2026-12-06 07:00").hour, 7)
        self.assertEqual(horas.normalizar_quando("2026-12-06T07:00:00-03:00").hour, 7)
        self.assertEqual(horas.normalizar_quando("2026-12-12").hour, horas.HORA_DIA_INTEIRO)
        for ruim in ("", "amanhã cedo", "25:00", "7:75"):
            with self.assertRaises(ValueError):
                horas.normalizar_quando(ruim)

    def test_repetir(self):
        self.assertEqual(horas.normalizar_repetir("todo dia"), "0,1,2,3,4,5,6")
        self.assertEqual(horas.normalizar_repetir("Dias úteis"), "0,1,2,3,4")
        self.assertEqual(horas.normalizar_repetir("segunda, quarta e sexta"), "0,2,4")
        self.assertEqual(horas.normalizar_repetir(["sáb", "dom"]), "5,6")
        self.assertEqual(horas.normalizar_repetir(""), "")
        self.assertEqual(horas.normalizar_repetir(None), "")
        with self.assertRaises(ValueError):
            horas.normalizar_repetir("às vezes")
        prox = horas.proxima_ocorrencia(7, 0, 0, {0}, depois=self.ref)   # segunda
        self.assertEqual(prox, dt.datetime(2026, 12, 7, 7, 0, tzinfo=FUSO))

    def test_falar(self):
        h = lambda hh, mm=0: horas.falar_hora(dt.datetime(2026, 1, 1, hh, mm, tzinfo=FUSO))
        self.assertEqual(h(7), "sete da manhã")
        self.assertEqual(h(16, 30), "quatro e meia da tarde")
        self.assertEqual(h(13, 15), "uma e quinze da tarde")
        self.assertEqual(h(12), "meio-dia")
        self.assertEqual(h(0), "meia-noite")
        self.assertEqual(h(22, 2), "dez e dois da noite")
        self.assertEqual(horas.falar_duracao(600), "dez minutos")
        self.assertEqual(horas.falar_duracao(5400), "uma hora e meia")
        self.assertEqual(horas.falar_duracao(150), "dois minutos e trinta segundos")
        self.assertEqual(horas.falar_duracao(7260), "duas horas e um minuto")
        self.assertEqual(horas.por_extenso(21), "vinte e um")
        self.assertEqual(horas.falar_quando(dt.datetime(2026, 12, 6, 13, 0, tzinfo=FUSO), self.ref),
                         "amanhã à uma da tarde")


if __name__ == "__main__":
    unittest.main()

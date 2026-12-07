"""Testes dos avisos sozinhos: diário de todo dia, aviso da agenda, alarme "7h" e vigia do PC.
Tudo com dados falsos: pasta temporária, relógio falso, git falso, Haiku falso, /sys e /proc falsos.

Rodar:  PYTHONPATH=. nice -n 19 .venv/bin/python -m unittest tests.test_jarvis -v
"""
import datetime as dt
import json
import sqlite3
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from tempo import banco, horas
from tempo import aviso_agenda
from tempo.agendador import Agendador

FUSO = horas.FUSO


# ======================================================================= agendador
class TestRotinas(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        banco.definir_pasta(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_diario_logo_depois_da_meia_noite_e_de_hora_em_hora(self):
        agora = [dt.datetime(2026, 12, 6, 23, 0, tzinfo=FUSO).timestamp()]
        a = Agendador(lambda ev: None, relogio=lambda: agora[0])
        chamadas = []
        a.todo_dia(0, 5, lambda: chamadas.append("meia-noite"), "diario")
        a.a_cada(3600, lambda: chamadas.append("hora"), "conferir")
        meia = dt.datetime(2026, 12, 7, 0, 5, tzinfo=FUSO).timestamp()
        # a próxima vez é a que vem primeiro: a conferência das 00:00
        self.assertEqual(a.rodar_rotinas(em_thread=False), agora[0] + 3600)
        self.assertEqual(chamadas, [])
        agora[0] += 3600                                  # 00:00
        self.assertEqual(a.rodar_rotinas(em_thread=False), meia)
        self.assertEqual(chamadas, ["hora"])
        agora[0] = meia + 1                               # 00:05
        prox = a.rodar_rotinas(em_thread=False)
        self.assertEqual(chamadas, ["hora", "meia-noite"])
        self.assertEqual(prox, dt.datetime(2026, 12, 7, 1, 0, tzinfo=FUSO).timestamp())
        # a do dia seguinte já está marcada
        diaria = [r for r in a._rotinas if r["nome"] == "diario"][0]
        self.assertEqual(diaria["proxima"], dt.datetime(2026, 12, 8, 0, 5, tzinfo=FUSO).timestamp())

    def test_rotina_com_erro_nao_derruba(self):
        agora = [1000.0]
        a = Agendador(lambda ev: None, relogio=lambda: agora[0])
        a.a_cada(10, lambda: 1 / 0, "quebrada", ja=True)
        self.assertEqual(a.rodar_rotinas(em_thread=False), 1010.0)


# ======================================================================= agenda
class TestAvisoAgenda(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        banco.definir_pasta(self._tmp.name)
        self.agora = [dt.datetime(2026, 12, 7, 14, 0, tzinfo=FUSO).timestamp()]
        self.a = Agendador(lambda ev: None, relogio=lambda: self.agora[0])
        self.falados, self.ilha = [], []

    def tearDown(self):
        self._tmp.cleanup()

    def _criar(self, tipo, minutos, texto, criado_ha=3600):
        ev = banco.criar(tipo, self.agora[0] + minutos * 60, texto=texto)
        with sqlite3.connect(banco.caminho()) as con:     # "criado" fica no passado
            con.execute("UPDATE eventos SET criado=? WHERE id=?", (self.agora[0] - criado_ha, ev["id"]))
        return ev

    def test_avisa_dez_minutos_antes_so_do_compromisso(self):
        aviso_agenda.ligar(self.a, self.falados.append, self.ilha.append, minutos=10)
        self._criar("compromisso", 30, "a reunião do clube")
        self._criar("alarme", 30, "")                    # alarme já toca: não duplica
        self._criar("lembrete", 30, "beber água")
        proxima = self.a.rodar_antecipadas()
        self.assertEqual(proxima, self.agora[0] + 20 * 60)
        self.assertEqual(self.falados, [])
        self.agora[0] += 20 * 60
        self.a.rodar_antecipadas()
        self.assertEqual(self.falados, ["Daqui a dez minutos tem a reunião do clube."])
        self.assertEqual(self.ilha, ["Em 10 min: a reunião do clube"])
        self.agora[0] += 30                               # não repete
        self.a.rodar_antecipadas()
        self.assertEqual(len(self.falados), 1)

    def test_minutos_configuraveis_e_desligado(self):
        aviso_agenda.ligar(self.a, self.falados.append, minutos=15)
        self._criar("compromisso", 60, "dentista")
        self.agora[0] += 45 * 60
        self.a.rodar_antecipadas()
        self.assertEqual(self.falados, ["Daqui a quinze minutos tem dentista."])
        b = Agendador(lambda ev: None, relogio=lambda: self.agora[0])
        self.assertEqual(aviso_agenda.ligar(b, self.falados.append, minutos=0), 0)
        self.assertEqual(b._antes, [])

    def test_compromisso_marcado_em_cima_da_hora_nao_avisa(self):
        aviso_agenda.ligar(self.a, self.falados.append, minutos=10)
        self._criar("compromisso", 5, "ligar pro Void", criado_ha=0)
        self.a.rodar_antecipadas()
        self.assertEqual(self.falados, [])

    def test_preferencia_lida_do_arquivo(self):
        from config import preferencias
        with mock.patch.object(preferencias, "arquivo", lambda: Path(self._tmp.name) / "p.json"):
            (Path(self._tmp.name) / "p.json").write_text(json.dumps({"aviso_agenda_min": 5}))
            self.assertEqual(aviso_agenda.ligar(self.a, self.falados.append), 5)
            preferencias.salvar(orbe="conversa")              # a central salva: o extra fica
            self.assertEqual(preferencias.extra("aviso_agenda_min"), 5)
            self.assertEqual(preferencias.ler(), {"palavra_ativacao": True, "orbe": "conversa"})
            self.assertEqual(preferencias.extra("silencio"), {"inicio": "23:30", "fim": "07:00"})
            self.assertFalse(preferencias.em_silencio({"silencio": None}))
            s = {"silencio": {"inicio": "23:30", "fim": "07:00"}}
            self.assertTrue(preferencias.em_silencio(s, dt.datetime(2026, 12, 7, 2, 0)))
            self.assertTrue(preferencias.em_silencio(s, dt.datetime(2026, 12, 7, 23, 45)))
            self.assertFalse(preferencias.em_silencio(s, dt.datetime(2026, 12, 7, 15, 0)))

    def test_gancho_de_agenda_externa_sem_repetir(self):
        q = (horas.agora() + dt.timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
        externos = [{"quando": q.isoformat(), "texto": "Prova de história"}]
        self.assertEqual(aviso_agenda.sincronizar(externos), 1)
        self.assertEqual(aviso_agenda.sincronizar(externos), 0)
        self.assertEqual([e["tipo"] for e in banco.pendentes()], ["compromisso"])


class TestAlarmeSete(unittest.TestCase):
    """'Atlas, coloca um alarme para 7h': o Haiku chama criar_alarme(hora='7h' ou '07:00')."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        banco.definir_pasta(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_alarme_7h_pelo_registro(self):
        from executor.registro import Registro
        reg = Registro(pasta_dados=Path(self._tmp.name), modulos=["tempo.ferramentas"])
        for hora in ("7h", "07:00", "7:00", "7"):
            r = reg.executar("criar_alarme", {"hora": hora})
            self.assertTrue(r.ok, r.mensagem)
            self.assertIn("sete da manhã", r.mensagem)
        evs = banco.pendentes()
        self.assertEqual(len(evs), 4)
        for ev in evs:
            q = horas.de_epoca(ev["quando"])
            self.assertEqual((ev["tipo"], q.hour, q.minute), ("alarme", 7, 0))
            self.assertGreater(ev["quando"], horas.agora().timestamp())


# ======================================================================= diário
class ClienteFalso:
    def __init__(self, texto="Hoje Ana mexeu no Atlas e jogou xadrez."):
        self.pedidos = []
        self.texto = texto
        self.messages = self

    def create(self, **kw):
        self.pedidos.append(kw["messages"][0]["content"])
        return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=self.texto)])


def git_falso(commits_por_repo):
    def rodar(cmd, **kw):
        repo = cmd[cmd.index("-C") + 1]
        if "--since=2026-12-05 00:00:00" not in cmd:
            return types.SimpleNamespace(returncode=0, stdout="")
        linhas = "\n".join(f"{i:040x}\t{s}" for i, s in enumerate(commits_por_repo.get(repo, []), 1))
        return types.SimpleNamespace(returncode=0, stdout=linhas)
    return rodar


class TestDiario(unittest.TestCase):
    DIA = dt.date(2026, 12, 5)

    def setUp(self):
        from memoria import diario
        self.diario = diario
        diario._dias_vazios.clear()
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.casa = base / "casa"
        self.dados = base / "dados"
        self.raiz = self.dados / "memoria"
        (self.raiz / "projetos").mkdir(parents=True)
        (self.raiz / "diario").mkdir()
        (self.raiz / "projetos" / "atlas.md").write_text("# Atlas, o assistente de voz\n\n- fato\n")
        (self.raiz / "projetos" / "blog.md").write_text("# Blog, blog de receitas\n")
        # repositórios falsos (só a pasta .git importa: o git é falso)
        self.repo_atlas = self.casa / "Atlas"
        self.repo_blog = self.casa / "Documentos" / "blog"
        for r in (self.repo_atlas, self.repo_blog):
            (r / ".git").mkdir(parents=True)
        # conversa do dia
        (self.dados / "conversas").mkdir(parents=True)
        (self.dados / "conversas" / "2026-12-05.txt").write_text("[22:00]\nAna: bora xadrez\nAtlas: bora!\n")
        # auditoria do dia: xadrez, estudo e TV
        con = sqlite3.connect(self.dados / "atlas.db")
        con.execute("CREATE TABLE auditoria (id INTEGER PRIMARY KEY, quando TEXT, ferramenta TEXT,"
                    " argumentos TEXT, nivel TEXT, confirmado INT, ok INT, verificado INT, mensagem TEXT,"
                    " duracao REAL)")
        linhas = [("2026-12-05 21:00:00", "abrir_xadrez", {"nivel": "medio"}, 1),
                  ("2026-12-05 21:30:00", "abrir_xadrez", {"continuar": True}, 1),
                  ("2026-12-05 22:00:00", "abrir_xadrez", {"nivel": "facil"}, 1),
                  ("2026-12-05 22:10:00", "criar_flashcards", {"assunto": "Revolução Industrial"}, 1),
                  ("2026-12-05 22:11:00", "marcar_card", {"acertou": True}, 1),
                  ("2026-12-05 22:12:00", "marcar_card", {"acertou": False}, 1),
                  ("2026-12-05 22:40:00", "buscar_na_tv", {"texto": "Naruto", "app": "Netflix"}, 1),
                  ("2026-12-06 00:10:00", "abrir_xadrez", {}, 1)]           # outro dia
        for q, f, a, ok in linhas:
            con.execute("INSERT INTO auditoria (quando, ferramenta, argumentos, ok) VALUES (?,?,?,?)",
                        (q, f, json.dumps(a), ok))
        con.commit()
        con.close()
        ms = lambda h, m=0: dt.datetime(2026, 12, 5, h, m).astimezone().timestamp() * 1000  # noqa: E731
        self.sessoes_json = [
            {"title": "Atlas: avisos sozinhos", "cwd": str(self.repo_atlas / ".claude" / "worktrees" / "x"),
             "lastActivityAt": ms(20), "createdAt": ms(19)},
            {"title": "Ideias para o Blog", "cwd": str(self.repo_blog), "lastActivityAt": ms(15)},
            {"title": "Vídeo curto — rascunho", "cwd": str(self.casa / ".config" / "Claude" / "scratch-workspaces" / "a"),
             "lastActivityAt": ms(11)},
            {"title": "Sessão de ontem", "cwd": str(self.repo_atlas), "lastActivityAt": ms(1) - 86400000 * 2},
        ]
        self.pasta_sessoes = base / "sessoes"
        for i, s in enumerate(self.sessoes_json):
            p = self.pasta_sessoes / "org" / "conta" / f"local_{i}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(s))
        self.git = git_falso({str(self.repo_atlas): ["Diário de todo dia",
                                                     "Contato: fulano@exemplo.com (11) 98765-4321"],
                              str(self.repo_blog): ["Roteiro do episódio 3"]})

    def tearDown(self):
        self._tmp.cleanup()

    def _sessoes(self):
        return self.diario.ler_sessoes(self.pasta_sessoes)

    def test_projeto_de(self):
        conhecidos = self.diario.projetos_conhecidos(self.raiz)
        pd = lambda c: self.diario.projeto_de(c, conhecidos, self.casa)   # noqa: E731
        self.assertEqual(pd(self.repo_atlas / ".claude" / "worktrees" / "agent-1"), "atlas")
        self.assertEqual(pd(self.repo_blog), "blog")
        self.assertEqual(pd(self.casa / "Documentos" / "jogo-novo"), "jogo-novo")
        self.assertIsNone(pd(self.casa / ".config" / "Claude" / "scratch-workspaces" / "x"))
        self.assertIsNone(pd("/tmp/qualquer"))
        self.assertEqual(conhecidos["atlas"], "Atlas")

    def test_monta_o_resumo_do_dia(self):
        info = self.diario.juntar_dia(self.DIA, self.dados, self.raiz, sessoes=self._sessoes(),
                                      repos=[self.repo_atlas], rodar=self.git, casa=self.casa)
        self.assertEqual(set(info["projetos"]), {"atlas", "blog"})
        self.assertEqual(info["projetos"]["atlas"]["sessoes"], ["Atlas: avisos sozinhos"])
        self.assertEqual(info["projetos"]["blog"]["commits"], ["Roteiro do episódio 3"])
        self.assertEqual(info["outras_sessoes"], ["Vídeo curto — rascunho"])
        a = info["atividades"]
        self.assertEqual(a["jogos"], ["xadrez com o Atlas (2 partidas)"])
        self.assertEqual(a["estudo"], ["flashcards de Revolução Industrial (2 cards, 1 certos)"])
        self.assertEqual(a["tv"], ["Naruto (Netflix)"])
        cliente = ClienteFalso()
        texto = self.diario.montar_texto(info, cliente, modelo="falso")
        self.assertTrue(texto.startswith("# 2026-12-05\n\nHoje Ana mexeu no Atlas"))
        self.assertIn("## Projetos", texto)
        self.assertIn("- Atlas: 2 commits: Diário de todo dia;", texto)
        self.assertIn("- Blog: 1 commit: Roteiro do episódio 3. sessões no Claude: \"Ideias para o Blog\".", texto)
        self.assertIn("## Com o Atlas", texto)
        self.assertIn("- TV: Naruto (Netflix).", texto)
        # o Haiku recebe a conversa e o que o PC registrou
        self.assertIn("bora xadrez", cliente.pedidos[0])
        self.assertIn("Roteiro do episódio 3", cliente.pedidos[0])
        # nada de email ou telefone no disco
        self.assertNotIn("@exemplo.com", texto)
        self.assertNotIn("98765", texto)

    def test_escreve_diario_historicos_e_nao_repete(self):
        cliente = ClienteFalso()
        hoje = dt.date(2026, 12, 6)
        feitos = self.diario.escrever_pendentes(self.dados, self.raiz, cliente=cliente, hoje=hoje,
                                                sessoes=self._sessoes(), repos=[self.repo_atlas],
                                                rodar=self.git, modelo="falso", casa=self.casa)
        # 05: tem tudo; 03: só a "sessão de ontem"; os outros dias da janela estão vazios
        self.assertEqual(feitos, [dt.date(2026, 12, 3), self.DIA])
        diario_md = self.raiz / "diario" / "2026" / "12" / "05.md"
        self.assertTrue(diario_md.exists())
        hist = (self.raiz / "projetos" / "atlas" / "historico.md").read_text()
        self.assertTrue(hist.startswith("# Histórico de Atlas\n"))
        linhas = [l for l in hist.splitlines() if l.startswith("- ")]
        self.assertEqual([l[2:12] for l in linhas], ["2026-12-03", "2026-12-05"])   # em ordem de data
        self.assertIn("Diário de todo dia", linhas[1])
        self.assertNotIn("@", hist)
        self.assertTrue((self.raiz / "projetos" / "blog" / "historico.md").exists())
        self.assertFalse((self.raiz / "projetos" / "video-curto-rascunho").exists())
        # de hora em hora: já tem tudo, não chama o Haiku de novo
        n = len(cliente.pedidos)
        again = self.diario.escrever_pendentes(self.dados, self.raiz, cliente=cliente, hoje=hoje,
                                               sessoes=self._sessoes(), repos=[self.repo_atlas],
                                               rodar=self.git, modelo="falso", casa=self.casa)
        self.assertEqual(again, [])
        self.assertEqual(len(cliente.pedidos), n)
        # apagar o diário e refazer não duplica a linha do histórico
        diario_md.unlink()
        self.diario.escrever_pendentes(self.dados, self.raiz, cliente=cliente, hoje=hoje,
                                       sessoes=self._sessoes(), repos=[self.repo_atlas],
                                       rodar=self.git, modelo="falso", casa=self.casa)
        hist2 = (self.raiz / "projetos" / "atlas" / "historico.md").read_text()
        self.assertEqual(hist2.count("- 2026-12-05:"), 1)

    def test_haiku_fora_do_ar_tenta_de_novo_depois(self):
        class Quebrado:
            messages = types.SimpleNamespace(create=mock.Mock(side_effect=RuntimeError("sem rede")))
        feitos = self.diario.escrever_pendentes(self.dados, self.raiz, cliente=Quebrado(),
                                                hoje=dt.date(2026, 12, 6), sessoes=self._sessoes(),
                                                repos=[self.repo_atlas], rodar=self.git, modelo="falso",
                                                casa=self.casa)
        self.assertEqual(feitos, [])
        self.assertFalse((self.raiz / "diario" / "2026" / "12" / "05.md").exists())
        self.assertNotIn(self.DIA, self.diario._dias_vazios)

    def test_memoria_atualiza_indice_e_le_historico(self):
        from config import ajustes
        from memoria import memoria
        sessoes = self._sessoes()
        with mock.patch.object(ajustes, "DADOS", self.dados), \
                mock.patch.object(self.diario, "ler_sessoes", lambda *a, **k: sessoes), \
                mock.patch.object(self.diario, "REPOS_FIXOS", [self.repo_atlas]), \
                mock.patch.object(self.diario.subprocess, "run", self.git), \
                mock.patch.object(Path, "home", staticmethod(lambda: self.casa)):
            feitos = memoria.resumir_dias_pendentes(cliente=ClienteFalso(), hoje=dt.date(2026, 12, 6))
            self.assertIn(self.DIA, feitos)
            indice = (self.raiz / "_indice.md").read_text()
            self.assertIn("- projetos/atlas/historico.md:", indice)
            self.assertIn("- projetos/atlas.md: Atlas, o assistente de voz", indice)
            self.assertIn("2026-12-05", memoria.ler("projetos/atlas/historico.md"))
            self.assertIn("Roteiro do episódio 3", memoria.ler("projetos/blog/historico.md"))
            self.assertEqual(memoria.ler("projetos/../perfil.md/historico.md"), "")

    def test_limpar(self):
        sujo = ("email ana@exemplo.org, tel (11) 91234-5678, +55 11 91234-5678, CPF 123.456.789-09, "
                "chave sk-ant-abcdefghijklmnop123, senha: batata123, mora na Rua das Flores, 120, CEP 01234-567")
        limpo = self.diario.limpar(sujo)
        for proibido in ("ana@", "91234", "123.456", "sk-ant", "batata", "Flores, 120", "01234-567"):
            self.assertNotIn(proibido, limpo)
        self.assertEqual(self.diario.limpar("2026-12-05: 3 commits"), "2026-12-05: 3 commits")


# ======================================================================= vigia do PC
from vigia import pc  # noqa: E402


class SensoresFalsos(pc.Sensores):
    def __init__(self):
        super().__init__(nucleos=4)
        self.graus, self.carga_, self.usada = 50.0, 0.5, 0.4
        self.procs = [{"nome": "o Google Chrome", "cpu": 180, "mem_gb": 3.2},
                      {"nome": "o próprio Atlas", "cpu": 5, "mem_gb": 1.0},
                      {"nome": "o Minecraft", "cpu": 90, "mem_gb": 4.5}]

    def leitura(self):
        return {"cpu_graus": self.graus, "temperaturas": {"cpu": self.graus}, "carga": self.carga_,
                "nucleos": 4, "carga_frac": self.carga_ / 4,
                "memoria": {"total_gb": 16.0, "livre_gb": 16 * (1 - self.usada), "usada": self.usada}}

    def processos(self, espera=1.0, dormir=None):
        return list(self.procs)


class TestVigia(unittest.TestCase):
    def setUp(self):
        self.t = [0.0]
        self.s = SensoresFalsos()
        self.avisos = []
        self.tela_cheia = False
        self.silencio = False
        self.acordado = False
        self.v = pc.Vigia(self.avisos.append, self.s, relogio=lambda: self.t[0],
                          em_tela_cheia=lambda: self.tela_cheia, silencio=lambda: self.silencio,
                          acordado=lambda: self.acordado)

    def rodar(self, segundos, passo=20):
        fim = self.t[0] + segundos
        while self.t[0] < fim:
            self.v.passo()
            self.t[0] += passo
        self.v.passo()

    def test_quente_por_mais_de_um_minuto_avisa_com_cooldown(self):
        self.s.graus = 88
        self.rodar(40)
        self.assertEqual(self.avisos, [])                 # só 40 s: ainda não
        self.rodar(30)
        self.assertEqual(len(self.avisos), 1)
        self.assertIn("88 graus", self.avisos[0])
        self.assertIn("o Google Chrome", self.avisos[0])
        self.assertNotIn("Atlas", self.avisos[0])
        self.rodar(20 * 60)                               # continua quente: cooldown segura
        self.assertEqual(len(self.avisos), 1)
        self.rodar(6 * 60)                                # passou 25 min
        self.assertEqual(len(self.avisos), 2)

    def test_pico_curto_nao_avisa(self):
        for g in (90, 90, 60, 90, 90, 60):
            self.s.graus = g
            self.v.passo()
            self.t[0] += 20
        self.assertEqual(self.avisos, [])

    def test_tela_cheia_so_avisa_se_perigo(self):
        self.tela_cheia = True
        self.s.graus = 90
        self.rodar(3 * 60)
        self.assertEqual(self.avisos, [])
        self.s.graus = 97
        self.rodar(20)
        self.assertEqual(len(self.avisos), 1)
        self.assertTrue(self.avisos[0].startswith("Atenção: o processador chegou a 97 graus"))
        self.rodar(5 * 60)                                # perigo tem cooldown próprio
        self.assertEqual(len(self.avisos), 1)

    def test_silencio_a_noite_menos_se_acordado(self):
        self.silencio = True
        self.s.graus = 88
        self.rodar(3 * 60)
        self.assertEqual(self.avisos, [])
        self.acordado = True                               # está conversando com o Atlas
        self.rodar(20)
        self.assertEqual(len(self.avisos), 1)

    def test_memoria_cheia_por_dois_minutos(self):
        self.s.usada = 0.95
        self.rodar(100)
        self.assertEqual(self.avisos, [])
        self.rodar(40)
        self.assertEqual(len(self.avisos), 1)
        self.assertIn("95 por cento", self.avisos[0])
        self.assertIn("o Minecraft, com 4,5 giga", self.avisos[0])   # o que mais ocupa memória

    def test_carga_alta_por_dois_minutos(self):
        self.s.carga_ = 6.0                                # 4 núcleos
        self.rodar(130)
        self.assertEqual(len(self.avisos), 1)
        self.assertIn("bem carregado", self.avisos[0])

    def test_nomes_amigaveis(self):
        self.assertEqual(pc.nome_amigavel("chrome"), "o Google Chrome")
        self.assertEqual(pc.nome_amigavel("Isolated Web Co"), "o Firefox")
        self.assertEqual(pc.nome_amigavel("java", "java -cp lwjgl.jar net.minecraft.client.main.Main"),
                         "o Minecraft")
        self.assertEqual(pc.nome_amigavel("python3", "python -m nucleo.principal"), "o próprio Atlas")
        self.assertEqual(pc.nome_amigavel("atlas", "python -m nucleo.atlas"), "o próprio Atlas")
        self.assertEqual(pc.nome_amigavel("blender"), "o Blender")
        self.assertEqual(pc.nome_amigavel("xyz"), "xyz")

    def test_ferramenta(self):
        r = pc.como_esta_o_pc(self.s)
        self.assertTrue(r.ok)
        self.assertIn("50 graus, tranquilo", r.mensagem)
        self.assertIn("o Google Chrome", r.mensagem)
        self.s.graus = 90
        self.assertIn("fecha alguma coisa", pc.como_esta_o_pc(self.s).mensagem)
        from executor.registro import Registro
        with tempfile.TemporaryDirectory() as d:
            self.assertIn("como_esta_o_pc", Registro(pasta_dados=Path(d), modulos=["vigia.pc"]).ferramentas)


class TestSensoresFalsos(unittest.TestCase):
    """/sys e /proc de mentira, no formato desta máquina (coretemp + nvme + thermal)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        b = Path(self._tmp.name)
        self.hw, self.th, self.proc = b / "hwmon", b / "thermal", b / "proc"

        def arq(p, txt):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(txt)
        arq(self.hw / "hwmon0" / "name", "acpitz\n")
        arq(self.hw / "hwmon0" / "temp1_input", "27800\n")
        arq(self.hw / "hwmon1" / "name", "nvme\n")
        arq(self.hw / "hwmon1" / "temp1_input", "43850\n")
        arq(self.hw / "hwmon1" / "temp1_label", "Composite\n")
        arq(self.hw / "hwmon3" / "name", "coretemp\n")
        arq(self.hw / "hwmon3" / "temp1_input", "86000\n")
        arq(self.hw / "hwmon3" / "temp1_label", "Package id 0\n")
        arq(self.hw / "hwmon3" / "temp2_input", "84000\n")
        arq(self.hw / "hwmon3" / "temp2_label", "Core 0\n")
        arq(self.th / "thermal_zone2" / "type", "x86_pkg_temp\n")
        arq(self.th / "thermal_zone2" / "temp", "70000\n")
        arq(self.proc / "loadavg", "13.20 9.00 5.00 2/900 1234\n")
        arq(self.proc / "meminfo", "MemTotal:       16000000 kB\nMemFree:  500000 kB\nMemAvailable:  1000000 kB\n")
        stat = "{pid} ({comm}) S 1 1 1 0 -1 0 0 0 0 0 {u} {s} 0 0 20 0 1 0 100 1000 {rss}\n"
        arq(self.proc / "100" / "stat", stat.format(pid=100, comm="chrome", u=500, s=100, rss=262144))
        arq(self.proc / "101" / "stat", stat.format(pid=101, comm="chrome", u=10, s=0, rss=262144))
        arq(self.proc / "200" / "stat", stat.format(pid=200, comm="java", u=50, s=0, rss=1048576))
        arq(self.proc / "200" / "cmdline", "java\x00-Djava.library.path=lwjgl\x00net.minecraft.Main\x00")

    def tearDown(self):
        self._tmp.cleanup()

    def test_leitura(self):
        s = pc.Sensores(self.hw, self.th, self.proc, nucleos=12)
        l = s.leitura()
        self.assertEqual(l["cpu_graus"], 86.0)            # coretemp ganha do thermal
        self.assertEqual(l["temperaturas"]["nvme"], 43.85)
        self.assertEqual(l["carga"], 13.2)
        self.assertAlmostEqual(l["carga_frac"], 1.1)
        self.assertAlmostEqual(l["memoria"]["usada"], 0.938, places=3)

    def test_sem_hwmon_usa_thermal(self):
        s = pc.Sensores(Path(self._tmp.name) / "nada", self.th, self.proc)
        self.assertEqual(s.leitura()["cpu_graus"], 70.0)

    def test_processos_juntados_por_nome(self):
        s = pc.Sensores(self.hw, self.th, self.proc, nucleos=12)
        s._tique, s._pagina = 100, 4096

        def mexer(_):                                     # 1 s depois: chrome gastou 0,8 s de CPU
            (self.proc / "100" / "stat").write_text(
                "100 (chrome) S 1 1 1 0 -1 0 0 0 0 0 570 110 0 0 20 0 1 0 100 1000 262144\n")
        procs = s.processos(1.0, dormir=mexer)
        self.assertEqual(procs[0]["nome"], "o Google Chrome")
        self.assertEqual(procs[0]["cpu"], 80)
        self.assertEqual(procs[0]["mem_gb"], 2.0)          # dois processos de 1 GB
        self.assertEqual(procs[1]["nome"], "o Minecraft")
        self.assertEqual(procs[1]["mem_gb"], 4.0)


if __name__ == "__main__":
    unittest.main()

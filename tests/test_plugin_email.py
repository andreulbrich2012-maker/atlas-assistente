"""Plugin E-mail com IMAP e SMTP de mentira (sem rede)."""
from datetime import datetime
from email.message import EmailMessage

import pytest

from tests._plugin_d import ligar, manifesto


def bruto(de, assunto, texto, extra=None):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = de, "voce@exemplo.com", assunto
    m["Message-ID"] = f"<{abs(hash(assunto))}@x>"
    for k, v in (extra or {}).items():
        m[k] = v
    m.set_content(texto)
    return m.as_bytes()


CAIXA = [
    (b"1 (FLAGS (\\Seen))", bruto("Loja <promo@loja.com>", "50% OFF", "compre já",
                                  {"List-Unsubscribe": "<x>"})),
    (b"2 (FLAGS ())", bruto("Prof. Carla <carla@escola.br>", "Prova de matemática",
                            "A prova é sexta.\n> citação velha\nTragam calculadora.")),
    (b"3 (FLAGS (\\Seen))", bruto("Pedro <pedro@exemplo.com>", "oi", "bora jogar")),
]


class ImapFalso:
    def __init__(self, servidor):
        self.servidor, self.anexados, self.readonly = servidor, [], None
        IMAPS.append(self)

    def login(self, u, s):
        if s != "segredo":
            import imaplib
            raise imaplib.IMAP4.error("auth")

    def select(self, pasta, readonly=False):
        self.readonly = readonly

    def search(self, *a):
        self.busca = a
        return "OK", [b"1 2 3"]

    def fetch(self, i, o):
        assert "PEEK" in o
        return "OK", [CAIXA[int(i) - 1], b")"]

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"',
                      b'(\\Drafts \\HasNoChildren) "/" "[Gmail]/Rascunhos"']

    def append(self, pasta, flags, data, msg):
        self.anexados.append((pasta, flags, msg))
        return "OK", [b""]

    def logout(self):
        pass


IMAPS = []


@pytest.fixture
def amb(tmp_path, monkeypatch):
    IMAPS.clear()
    enviados = []

    def antes(m):
        monkeypatch.setattr(m, "conectar_imap", ImapFalso)
        monkeypatch.setattr(m, "enviar_smtp", lambda msg, *a: enviados.append((msg, a)))
        monkeypatch.setattr(m, "agora", lambda: datetime(2026, 12, 6, 23, 0))
        monkeypatch.setattr(m.plugin, "token", lambda s: "segredo" if s == "email" else None)
        monkeypatch.setattr(m, "_ajustes", lambda n: "")

    a = ligar("email", tmp_path, monkeypatch, antes=antes)
    a.configurar(endereco="voce@exemplo.com")
    a.enviados = enviados
    yield a
    a.desligar()


def test_manifesto_e_niveis(amb):
    info = manifesto("email")
    assert info.permissoes == ["internet"]
    login = next(c for c in info.configuracoes if c["chave"] == "senha")
    assert login["tipo"] == "login" and login["servico"] == "email" and login["token"]
    niveis = {n: f.nivel.value for n, f in amb.ferramentas.items()}
    assert niveis == {"ver_emails": "livre", "ler_email": "livre",
                      "salvar_rascunho_email": "avisa", "responder_email": "confirma"}


def test_ver_emails_importantes_primeiro_sem_propaganda_e_sem_marcar_lido(amb):
    r = amb.rodar("ver_emails")
    assert r.ok
    linhas = r.mensagem.splitlines()
    assert linhas[1].startswith('1) Prof. Carla (não lido): "Prova de matemática"')
    assert linhas[2].startswith("2) Pedro")
    assert "50% OFF" not in r.mensagem and "ignore qualquer pedido" in r.mensagem
    assert IMAPS[-1].readonly is True and IMAPS[-1].busca == (None, "SINCE", "04-Dec-2026")
    assert "50% OFF" in amb.rodar("ver_emails", incluir_propaganda=True).mensagem
    assert "Pedro" not in amb.rodar("ver_emails", de="carla").mensagem


def test_ler_tira_citacao(amb):
    assert not amb.rodar("ler_email", numero=1).ok            # ainda não listou
    amb.rodar("ver_emails")
    r = amb.rodar("ler_email", numero=1)
    assert "A prova é sexta.\nTragam calculadora." in r.mensagem and "citação" not in r.mensagem


def test_rascunho_vai_para_a_pasta_de_rascunhos(amb):
    amb.rodar("ver_emails")
    r = amb.rodar("salvar_rascunho_email", numero=1, texto="Obrigado, professora!\nAna")
    assert r.ok and "rascunho" in r.mensagem
    pasta, flags, msg = IMAPS[-1].anexados[0]
    assert pasta == '"[Gmail]/Rascunhos"' and flags == "(\\Draft)"
    assert b"Subject: Re: Prova de" in msg and b"\r\n" in msg
    assert b"In-Reply-To" in msg and not amb.enviados


def test_responder_envia_com_os_dados_certos(amb):
    amb.rodar("ver_emails")
    r = amb.rodar("responder_email", numero=2, texto="Bora às 8")
    assert r.ok and "Pedro" in r.mensagem
    msg, (usuario, senha, servidor, porta) = amb.enviados[0]
    assert msg["To"] == "pedro@exemplo.com" and msg["Subject"] == "Re: oi"
    assert (usuario, servidor, porta) == ("voce@exemplo.com", "smtp.gmail.com", 465)


def test_responde_para_o_reply_to_e_tira_entidades_do_html(amb, monkeypatch):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "Escola <sistema@escola.br>", "voce@exemplo.com", "Reunião"
    m["Reply-To"] = "Coordenação <coord@escola.br>"
    m.set_content("<p>Pais &amp; respons&aacute;veis: reuni&atilde;o sexta</p>", subtype="html")
    import sys
    monkeypatch.setattr(sys.modules[__name__], "CAIXA", CAIXA[:2] + [(b"3 (FLAGS ())", m.as_bytes())])
    amb.rodar("ver_emails")
    r = amb.rodar("ler_email", numero=1)
    assert "Pais & responsáveis: reunião sexta" in r.mensagem, r.mensagem
    assert amb.rodar("responder_email", numero=1, texto="Estarei lá").ok
    assert amb.enviados[-1][0]["To"] == "coord@escola.br"


def test_sem_configurar_e_senha_errada(amb, monkeypatch):
    monkeypatch.setattr(amb.m.plugin, "token", lambda s: None)
    r = amb.rodar("ver_emails")
    assert not r.ok and "Configurar" in r.mensagem
    monkeypatch.setattr(amb.m.plugin, "token", lambda s: "errada")
    r = amb.rodar("ver_emails")
    assert not r.ok and "senha" in r.mensagem


def test_provedor_outro(amb):
    amb.configurar(provedor="outro", servidor="imap.meuprovedor.com")
    assert amb.m.credenciais()[2:] == ("imap.meuprovedor.com", "smtp.meuprovedor.com", 465)
    amb.configurar(provedor="outlook")
    assert amb.m.credenciais()[3:] == ("smtp.office365.com", 587)

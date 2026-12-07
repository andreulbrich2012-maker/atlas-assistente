# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Controle dos pais (desligado por padrão).

- Tempo de tela: uma thread parada num Event acorda 1 vez por minuto e soma 1 minuto ao dia
  se a tela está em uso (não travada e com mexida no teclado/mouse nos últimos 5 min). Avisa
  antes de acabar, avisa quando acaba e, se os pais escolheram, trava a tela (loginctl).
- Horário permitido: fora dele, avisa uma vez e (se escolhido) trava a tela.
- PIN dos pais: guardado só como hash (pbkdf2) na pasta de dados. Com PIN criado, as
  configurações do app ficam TRAVADAS: uma mudança feita sem "destravar" (com o PIN) é
  ignorada e o Atlas avisa. Liberar mais tempo hoje e mexer nos sites também pedem o PIN.
- Sites proibidos: bloquear de verdade exige administrador (arquivo /etc/hosts ou política do
  navegador). O plugin NÃO usa sudo: gera o trecho pronto e explica como um adulto aplica.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import shutil
import subprocess
import sys
import threading
from datetime import date, datetime, timedelta

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

PADROES = {"limite_semana": 120, "limite_fim_semana": 180, "inicio": "07:00", "fim": "21:30",
           "aviso_antes": 10, "ao_acabar": "avisar", "sites_bloqueados": ""}
OCIOSO_MS = 5 * 60 * 1000            # sem mexer há 5 min = não conta
DESTRAVA_MIN = 10                    # quanto tempo o app fica destravado depois do PIN
TENTATIVAS = 5                       # PIN errado 5 vezes = espera 10 min
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]

_trava = threading.RLock()
_parar = threading.Event()
_thread: threading.Thread | None = None
_estado_aviso: dict = {}             # o que já foi avisado hoje (não repete)


def _agora() -> datetime:
    return datetime.now()


# ---------- arquivos ----------

def _ler(nome: str, padrao):
    try:
        with open(plugin.pasta / nome, encoding="utf-8") as f:
            dado = json.load(f)
        return dado if isinstance(dado, type(padrao)) else padrao
    except Exception:
        return padrao


def _gravar(nome: str, dado) -> None:
    destino = plugin.pasta / nome
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(dado, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(destino)


# ---------- PIN ----------

def _hash(pin: str, sal: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(sal), 120_000).hex()


def _limpar_pin(pin) -> str:
    return re.sub(r"\D", "", str(pin or ""))


def tem_pin() -> bool:
    return bool(_ler("pin.json", {}).get("hash"))


def _conferir_pin(pin) -> Resultado | None:
    """None se o PIN está certo; senão o Resultado de erro (curto)."""
    dados = _ler("pin.json", {})
    if not dados.get("hash"):
        return Resultado(False, "Ainda não tem PIN dos pais. Um adulto precisa criar um primeiro.")
    agora = _agora().timestamp()
    if dados.get("espera_ate", 0) > agora:
        falta = int((dados["espera_ate"] - agora) // 60) + 1
        return Resultado(False, f"PIN errado muitas vezes. Tente de novo em {falta} minutos.")
    pin = _limpar_pin(pin)
    if pin and hmac.compare_digest(_hash(pin, dados["sal"]), dados["hash"]):
        dados["erros"] = 0
        _gravar("pin.json", dados)
        return None
    dados["erros"] = int(dados.get("erros", 0)) + 1
    if dados["erros"] >= TENTATIVAS:
        dados["erros"], dados["espera_ate"] = 0, agora + 600
    _gravar("pin.json", dados)
    return Resultado(False, "PIN errado." if pin else "Preciso do PIN dos pais para isso.")


# ---------- configurações (travadas pelo PIN) ----------

def _destravado() -> bool:
    return _ler("estado.json", {}).get("destravado_ate", 0) > _agora().timestamp()


def cfg() -> dict:
    """As configurações que valem: as do app, ou as últimas aprovadas se há PIN."""
    atuais = {**PADROES, **plugin.configuracoes}
    if not tem_pin():
        return atuais
    aprovadas = _ler("estado.json", {}).get("aprovadas")
    return {**PADROES, **aprovadas} if isinstance(aprovadas, dict) else atuais


def _aprovar(config: dict) -> None:
    estado = _ler("estado.json", {})
    estado["aprovadas"] = {k: config.get(k, v) for k, v in PADROES.items()}
    _gravar("estado.json", estado)


def _minutos(hora: str, padrao: str) -> int:
    try:
        h, m = str(hora or padrao).split(":")
        return int(h) * 60 + int(m)
    except ValueError:
        h, m = padrao.split(":")
        return int(h) * 60 + int(m)


def _texto_tempo(minutos: int) -> str:
    minutos = max(0, int(minutos))
    h, m = divmod(minutos, 60)
    if h and m:
        return f"{h}h{m:02d}"
    if h:
        return f"{h} hora" + ("s" if h > 1 else "")
    return f"{m} minuto" + ("s" if m != 1 else "")


def limite_do_dia(dia: date) -> int:
    c = cfg()
    return int(c["limite_fim_semana"] if dia.weekday() >= 5 else c["limite_semana"])


def _uso() -> dict:
    return _ler("uso.json", {})


def usado(dia: date) -> int:
    return int(_uso().get(dia.isoformat(), {}).get("min", 0))


def extra(dia: date) -> int:
    return int(_uso().get(dia.isoformat(), {}).get("extra", 0))


def restante(dia: date) -> int | None:
    """Minutos que ainda dá para usar hoje (None = sem limite)."""
    limite = limite_do_dia(dia)
    if limite <= 0:
        return None
    return limite + extra(dia) - usado(dia)


def no_horario(agora: datetime) -> bool:
    c = cfg()
    ini, fim = _minutos(c["inicio"], "07:00"), _minutos(c["fim"], "21:30")
    m = agora.hour * 60 + agora.minute
    return ini <= m < fim if ini <= fim else (m >= ini or m < fim)


# ---------- tela ----------

def _rodar(cmd: list) -> str:
    if not shutil.which(cmd[0]):
        return ""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def tela_em_uso() -> bool:
    """A tela está destravada e alguém mexeu nos últimos 5 min? Na dúvida, conta."""
    if not sys.platform.startswith("linux"):
        return True
    travada = _rodar(["gdbus", "call", "--session", "--dest", "org.gnome.ScreenSaver",
                      "--object-path", "/org/gnome/ScreenSaver",
                      "--method", "org.gnome.ScreenSaver.GetActive"])
    if "true" in travada:
        return False
    ocioso = _rodar(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor",
                     "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
                     "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime"])
    numero = re.search(r"(\d+)", ocioso.replace("uint64", ""))
    return not (numero and int(numero.group(1)) > OCIOSO_MS)


def travar_tela() -> bool:
    if "controlar_pc" not in plugin.permissoes:
        return False
    if sys.platform.startswith("win"):
        cmds = [["rundll32.exe", "user32.dll,LockWorkStation"]]
    elif sys.platform == "darwin":
        cmds = [["pmset", "displaysleepnow"]]
    else:
        cmds = [["loginctl", "lock-session"], ["xdg-screensaver", "lock"]]
    for cmd in cmds:
        if shutil.which(cmd[0]):
            try:
                if subprocess.run(cmd, capture_output=True, timeout=5).returncode == 0:
                    return True
            except (OSError, subprocess.SubprocessError):
                continue
    return False


# ---------- o minuto da thread ----------

def _avisar_uma_vez(chave: str, texto: str) -> None:
    hoje = _agora().date().isoformat()
    if _estado_aviso.get("dia") != hoje:
        _estado_aviso.clear()
        _estado_aviso["dia"] = hoje
    if chave not in _estado_aviso:
        _estado_aviso[chave] = True
        plugin.avisar(texto)


def contar_minuto() -> None:
    """Roda a cada minuto: soma o uso e avisa/trava quando precisa."""
    if not tela_em_uso():
        return
    agora = _agora()
    hoje = agora.date()
    c = cfg()
    with _trava:
        uso = _uso()
        dia = uso.setdefault(hoje.isoformat(), {})
        dia["min"] = int(dia.get("min", 0)) + 1
        if not no_horario(agora):
            dia["fora"] = int(dia.get("fora", 0)) + 1
        for velho in sorted(uso)[:-60]:        # guarda só os últimos 60 dias
            uso.pop(velho, None)
        _gravar("uso.json", uso)
    bloquear = c["ao_acabar"] == "bloquear"
    if not no_horario(agora):
        _avisar_uma_vez("fora", f"Agora não é horário de usar o computador. "
                                f"O horário é das {c['inicio']} às {c['fim']}.")
        if bloquear:
            travar_tela()
        return
    falta = restante(hoje)
    if falta is None:
        return
    aviso = int(c["aviso_antes"])
    if 0 < falta <= aviso:
        _avisar_uma_vez(f"antes{extra(hoje)}", f"Faltam {_texto_tempo(falta)} de tela hoje.")
    elif falta <= 0:
        _avisar_uma_vez(f"acabou{extra(hoje)}", "Acabou o tempo de tela de hoje.")
        if bloquear:
            travar_tela()


def _vigiar():
    if _parar.wait(60):
        return
    while not _parar.is_set():
        try:
            contar_minuto()
        except Exception:
            pass                               # nunca derruba nada; tenta no próximo minuto
        if _parar.wait(60):
            return


# ---------- sites ----------

def _site_limpo(site: str) -> str:
    site = str(site or "").strip().lower()
    site = re.sub(r"^[a-z]+://", "", site).split("/")[0].removeprefix("www.")
    return site if re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", site) else ""


def sites() -> list:
    da_config = [_site_limpo(s) for s in re.split(r"[,;\s]+", cfg()["sites_bloqueados"])]
    extras = _ler("estado.json", {}).get("sites", [])
    tirados = set(_ler("estado.json", {}).get("sites_tirados", []))
    todos = [s for s in da_config + list(extras) if s and s not in tirados]
    return list(dict.fromkeys(todos))


def _arquivo_hosts() -> str:
    linhas = ["# Atlas: sites proibidos pelo Controle dos pais"]
    for s in sites():
        linhas += [f"0.0.0.0 {s}", f"0.0.0.0 www.{s}"]
    caminho = plugin.pasta / "bloqueio_hosts.txt"
    caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return str(caminho)


# ---------- ferramentas ----------

@plugin.ferramenta(
    descricao="Diz quanto tempo de tela (computador) já foi usado hoje, quanto ainda falta e o "
              "horário permitido pelo controle dos pais.",
    parametros={})
def tempo_de_tela() -> Resultado:
    agora = _agora()
    hoje = agora.date()
    c = cfg()
    falta = restante(hoje)
    partes = [f"Hoje já foram {_texto_tempo(usado(hoje))} de tela."]
    if falta is None:
        partes.append("Hoje não tem limite.")
    elif falta > 0:
        partes.append(f"Ainda tem {_texto_tempo(falta)}.")
    else:
        partes.append("O tempo de hoje acabou.")
    if not no_horario(agora):
        partes.append(f"Agora está fora do horário, que é das {c['inicio']} às {c['fim']}.")
    return Resultado(True, " ".join(partes),
                     dados={"usado_min": usado(hoje), "restante_min": falta,
                            "inicio": c["inicio"], "fim": c["fim"]})


@plugin.ferramenta(
    descricao="Relatório de tempo de tela para os pais: minutos por dia, média, dias que passaram "
              "do limite e uso fora do horário. Use quando pedirem o relatório ou o resumo da semana.",
    parametros={"dias": {"type": "integer", "minimum": 1, "maximum": 60,
                         "description": "Quantos dias olhar (padrão 7)."}})
def relatorio_tempo_de_tela(dias: int = 7) -> Resultado:
    dias = max(1, min(60, int(dias or 7)))
    hoje = _agora().date()
    uso = _uso()
    linhas, total, passou, fora = [], 0, 0, 0
    for i in range(dias - 1, -1, -1):
        d = hoje - timedelta(days=i)
        reg = uso.get(d.isoformat(), {})
        m, f = int(reg.get("min", 0)), int(reg.get("fora", 0))
        limite = limite_do_dia(d) + int(reg.get("extra", 0))
        acima = limite_do_dia(d) > 0 and m > limite
        total, fora, passou = total + m, fora + f, passou + acima
        linhas.append(f"{DIAS[d.weekday()]} {d:%d/%m}: {_texto_tempo(m)}"
                      + (f" (limite {_texto_tempo(limite)}, passou)" if acima else "")
                      + (f", {_texto_tempo(f)} fora do horário" if f else ""))
    media = total // dias
    texto = (f"Relatório de tempo de tela — últimos {dias} dias\n\n" + "\n".join(linhas)
             + f"\n\nTotal: {_texto_tempo(total)}. Média: {_texto_tempo(media)} por dia."
             + f"\nSites proibidos: {', '.join(sites()) or 'nenhum'}.\n")
    caminho = plugin.pasta / "relatorio.txt"
    caminho.write_text(texto, encoding="utf-8")
    plugin.mostrar(f"Tela: média {_texto_tempo(media)}/dia")
    fala = f"Nos últimos {dias} dias, a média foi {_texto_tempo(media)} por dia."
    if passou:
        fala += f" Passou do limite em {passou} dia" + ("s." if passou > 1 else ".")
    if fora:
        fala += f" Usou {_texto_tempo(fora)} fora do horário."
    return Resultado(True, fala, dados={"dias": linhas, "arquivo": str(caminho)})


@plugin.ferramenta(
    descricao="Cria ou troca o PIN dos pais (4 a 8 números), que trava o controle dos pais. "
              "Para trocar, precisa do PIN atual. Use só quando um adulto pedir.",
    parametros={"pin_novo": {"type": "string", "description": "4 a 8 números"},
                "pin_atual": {"type": "string", "description": "O PIN de agora (se já existe)"}},
    obrigatorios=["pin_novo"], nivel="confirma")
def definir_pin_dos_pais(pin_novo: str, pin_atual: str = "") -> Resultado:
    novo = _limpar_pin(pin_novo)
    if not 4 <= len(novo) <= 8:
        return Resultado(False, "O PIN precisa ter de 4 a 8 números.")
    if tem_pin():
        erro = _conferir_pin(pin_atual)
        if erro:
            return erro
    sal = secrets.token_hex(16)
    with _trava:
        _gravar("pin.json", {"sal": sal, "hash": _hash(novo, sal), "erros": 0})
        _aprovar({**PADROES, **plugin.configuracoes})
    return Resultado(True, "PIN dos pais guardado. Agora as configurações ficam travadas.")


@plugin.ferramenta(
    descricao="Destrava as configurações do controle dos pais por 10 minutos, com o PIN, para um "
              "adulto mudar limites e horários no app do Atlas.",
    parametros={"pin": {"type": "string"}}, obrigatorios=["pin"], nivel="avisa")
def destravar_controle_dos_pais(pin: str) -> Resultado:
    erro = _conferir_pin(pin)
    if erro:
        return erro
    with _trava:
        estado = _ler("estado.json", {})
        estado["destravado_ate"] = _agora().timestamp() + DESTRAVA_MIN * 60
        _gravar("estado.json", estado)
        _aprovar({**PADROES, **plugin.configuracoes})
    return Resultado(True, f"Destravado por {DESTRAVA_MIN} minutos. Pode mudar no app do Atlas.")


@plugin.ferramenta(
    descricao="Libera mais tempo de tela só hoje. Precisa do PIN dos pais.",
    parametros={"minutos": {"type": "integer", "minimum": 5, "maximum": 600},
                "pin": {"type": "string"}},
    obrigatorios=["minutos"], nivel="avisa")
def liberar_mais_tempo(minutos: int, pin: str = "") -> Resultado:
    erro = _conferir_pin(pin)
    if erro:
        return erro
    minutos = max(5, min(600, int(minutos)))
    hoje = _agora().date().isoformat()
    with _trava:
        uso = _uso()
        dia = uso.setdefault(hoje, {})
        dia["extra"] = int(dia.get("extra", 0)) + minutos
        _gravar("uso.json", uso)
    falta = restante(_agora().date())
    return Resultado(True, f"Liberei mais {_texto_tempo(minutos)} hoje."
                     + (f" Agora tem {_texto_tempo(falta)}." if falta and falta > 0 else ""))


@plugin.ferramenta(
    descricao="Diz quais sites estão proibidos pelo controle dos pais e como bloquear de verdade "
              "(precisa de um adulto com senha de administrador). Use para 'como bloquear sites'.",
    parametros={})
def sites_proibidos() -> Resultado:
    lista = sites()
    if not lista:
        return Resultado(True, "Nenhum site proibido ainda. Os pais podem colocar em Configurar.")
    arquivo = _arquivo_hosts()
    if sys.platform.startswith("win"):
        hosts = r"C:\Windows\System32\drivers\etc\hosts"
    else:
        hosts = "/etc/hosts"
    passo = (f"Um adulto, como administrador, junta o arquivo {arquivo} ao fim de {hosts}"
             + (f" (no Linux: sudo sh -c 'cat \"{arquivo}\" >> /etc/hosts')." if hosts == "/etc/hosts"
                else "."))
    return Resultado(True, f"Sites proibidos: {', '.join(lista)}. Para bloquear de verdade "
                           "precisa de um adulto com senha de administrador; deixei o passo a "
                           "passo pronto na tela.",
                     dados={"sites": lista, "arquivo": arquivo, "passo": passo,
                            "outra_opcao": "Ou trocar o DNS do roteador para 1.1.1.3 e 1.0.0.3 "
                                           "(Cloudflare para famílias, grátis), que bloqueia "
                                           "conteúdo adulto na casa toda."})


@plugin.ferramenta(
    descricao="Põe ou tira um site da lista de sites proibidos. Precisa do PIN dos pais.",
    parametros={"site": {"type": "string", "description": "Ex.: tiktok.com"},
                "proibir": {"type": "boolean", "description": "true = proibir, false = liberar"},
                "pin": {"type": "string"}},
    obrigatorios=["site"], nivel="avisa")
def mudar_site_proibido(site: str, proibir: bool = True, pin: str = "") -> Resultado:
    erro = _conferir_pin(pin)
    if erro:
        return erro
    nome = _site_limpo(site)
    if not nome:
        return Resultado(False, "Não entendi o endereço do site.")
    with _trava:
        estado = _ler("estado.json", {})
        extras, tirados = set(estado.get("sites", [])), set(estado.get("sites_tirados", []))
        if proibir:
            extras.add(nome)
            tirados.discard(nome)
        else:
            extras.discard(nome)
            tirados.add(nome)
        estado["sites"], estado["sites_tirados"] = sorted(extras), sorted(tirados)
        _gravar("estado.json", estado)
    if sites():
        _arquivo_hosts()
    return Resultado(True, f"{nome} {'entrou na' if proibir else 'saiu da'} lista de proibidos.")


# ---------- prompt, ligar e desligar ----------

@plugin.filtro("prompt")
def _regras(texto: str) -> str:
    return (texto + "\n\nControle dos pais ligado: nunca ajude a burlar o limite de tempo de "
            "tela, os horários ou os sites proibidos, nem a descobrir o PIN dos pais. Não repita "
            "o PIN em voz alta.")


@plugin.ao_mudar_configuracoes
def _mudou(novas: dict):
    if not tem_pin():
        return
    if _destravado():
        _aprovar({**PADROES, **novas})
        return
    plugin.avisar("O controle dos pais está travado. Para mudar, um adulto diz o PIN para "
                  "destravar.")


@plugin.ao_ligar
def _ligar():
    global _thread
    with _trava:
        estado = _ler("estado.json", {})
        if tem_pin() and isinstance(estado.get("aprovadas"), dict):
            atuais = {**PADROES, **plugin.configuracoes}
            if any(atuais.get(k) != v for k, v in estado["aprovadas"].items()):
                plugin.mostrar("Controle dos pais: mudança sem PIN ignorada.")
    _estado_aviso.clear()
    _parar.clear()
    _thread = threading.Thread(target=_vigiar, daemon=True, name="controle-pais")
    _thread.start()


@plugin.ao_desligar
def _desligar():
    _parar.set()


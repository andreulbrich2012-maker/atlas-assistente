"""Configurações que um plugin declara no plugin.toml e que o app monta sozinho.

    [[configuracoes]]
    chave = "cidade"             # minúsculas, números e _ (único no plugin)
    tipo = "texto"               # escolha, liga_desliga, texto, numero, hora, login
    titulo = "Sua cidade"        # o que aparece no app (padrão: a chave)
    ajuda = "Para a previsão."   # frase cinza embaixo (opcional)
    padrao = "Curitiba"

Extras por tipo:
  escolha       opcoes = ["a", "b"]  ou  opcoes = [{valor = "a", titulo = "A"}, ...]
  numero        minimo, maximo, passo (inteiro se padrão, mínimo e máximo forem inteiros)
  texto         maximo (letras, padrão 500), dica (texto cinza dentro do campo)
  hora          "HH:MM"
  login         servico (padrão: a chave), token = true (deixa colar um token) e/ou
                [configuracoes.oauth] autorizar, token_url, cliente_id, escopos = [...]
                e/ou site = "https://..." (a pessoa entra sozinha no site, no Chrome do Atlas:
                o Atlas nunca vê o e-mail nem a senha; quem guarda a sessão é o Chrome do PC).
                O login NUNCA vai para o preferencias.json: fica em plugins/segredos.py.

Os valores escolhidos ficam em preferencias.json → plugins.<nome>.config.
"""
from __future__ import annotations

import re

TIPOS = ("escolha", "liga_desliga", "texto", "numero", "hora", "login")
CHAVE_VALIDA = re.compile(r"[a-z][a-z0-9_]{0,39}")
HORA = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


class ErroConfig(ValueError):
    """Schema de configurações errado no plugin.toml (mensagem em português)."""


def _opcoes(cru) -> list:
    if not isinstance(cru, list) or not cru:
        raise ErroConfig("escolha precisa de opcoes = [...]")
    saida = []
    for o in cru:
        if isinstance(o, dict) and "valor" in o:
            saida.append({"valor": str(o["valor"]), "titulo": str(o.get("titulo", o["valor"]))})
        elif isinstance(o, (str, int, float)) and not isinstance(o, bool):
            saida.append({"valor": str(o), "titulo": str(o)})
        else:
            raise ErroConfig("cada opção é um texto ou {valor, titulo}")
    return saida


def ler_schema(cru) -> list:
    """Valida [[configuracoes]] do plugin.toml. Devolve a lista normalizada ou ErroConfig."""
    if cru is None:
        return []
    if not isinstance(cru, list):
        raise ErroConfig("configuracoes precisa ser uma lista ([[configuracoes]])")
    campos, vistas = [], set()
    for c in cru:
        if not isinstance(c, dict):
            raise ErroConfig("cada configuração é uma tabela [[configuracoes]]")
        chave, tipo = c.get("chave"), c.get("tipo")
        if not isinstance(chave, str) or not CHAVE_VALIDA.fullmatch(chave):
            raise ErroConfig(f"chave inválida: {chave!r} (minúsculas, números e _)")
        if chave in vistas:
            raise ErroConfig(f"chave repetida: {chave}")
        vistas.add(chave)
        if tipo not in TIPOS:
            raise ErroConfig(f"tipo desconhecido em {chave}: {tipo!r} (use {', '.join(TIPOS)})")
        campo = {"chave": chave, "tipo": tipo, "titulo": str(c.get("titulo") or chave),
                 "ajuda": str(c.get("ajuda") or "")}
        if tipo == "escolha":
            campo["opcoes"] = _opcoes(c.get("opcoes"))
            valores = [o["valor"] for o in campo["opcoes"]]
            padrao = str(c["padrao"]) if "padrao" in c else valores[0]
            if padrao not in valores:
                raise ErroConfig(f"o padrão de {chave} não está nas opções")
        elif tipo == "liga_desliga":
            padrao = c.get("padrao", False)
            if not isinstance(padrao, bool):
                raise ErroConfig(f"o padrão de {chave} é true ou false")
        elif tipo == "texto":
            campo["maximo"] = int(c.get("maximo", 500))
            campo["dica"] = str(c.get("dica") or "")
            padrao = c.get("padrao", "")
            if not isinstance(padrao, str):
                raise ErroConfig(f"o padrão de {chave} é um texto")
        elif tipo == "numero":
            minimo, maximo = c.get("minimo"), c.get("maximo")
            padrao = c.get("padrao", minimo if minimo is not None else 0)
            for v in (minimo, maximo, padrao):
                if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
                    raise ErroConfig(f"minimo, maximo e padrao de {chave} são números")
            if minimo is not None and maximo is not None and minimo > maximo:
                raise ErroConfig(f"em {chave}, minimo é maior que maximo")
            inteiro = all(isinstance(v, int) for v in (minimo, maximo, padrao) if v is not None)
            campo.update(minimo=minimo, maximo=maximo, inteiro=inteiro,
                         passo=c.get("passo", 1 if inteiro else 0.5))
        elif tipo == "hora":
            padrao = c.get("padrao", "08:00")
            if not isinstance(padrao, str) or not HORA.fullmatch(padrao):
                raise ErroConfig(f"o padrão de {chave} é uma hora \"HH:MM\"")
        else:                                                   # login
            campo["servico"] = str(c.get("servico") or chave)
            if not CHAVE_VALIDA.fullmatch(campo["servico"]):
                raise ErroConfig(f"servico inválido em {chave}")
            oauth = c.get("oauth")
            if oauth is not None:
                if not isinstance(oauth, dict) or not all(
                        isinstance(oauth.get(k), str) and oauth[k]
                        for k in ("autorizar", "token_url", "cliente_id")):
                    raise ErroConfig(f"oauth de {chave} precisa de autorizar, token_url e cliente_id")
                for k in ("autorizar", "token_url"):
                    if not oauth[k].startswith(("https://", "http://127.0.0.1", "http://localhost")):
                        raise ErroConfig(f"{k} de {chave} precisa ser https")
                escopos = oauth.get("escopos", [])
                campo["oauth"] = {"autorizar": oauth["autorizar"], "token_url": oauth["token_url"],
                                  "cliente_id": oauth["cliente_id"],
                                  "escopos": [str(e) for e in escopos] if isinstance(escopos, list) else []}
            site = c.get("site")
            if site is not None:
                if not isinstance(site, str) or not site.startswith("https://"):
                    raise ErroConfig(f"o site de {chave} precisa ser https")
                campo["site"] = site
            campo["token"] = bool(c.get("token", oauth is None and site is None))
            if not campo["token"] and "oauth" not in campo and "site" not in campo:
                raise ErroConfig(f"o login {chave} precisa de oauth, site ou token = true")
            campos.append(campo)
            continue
        ok, padrao = validar(campo, padrao)
        if not ok:
            raise ErroConfig(f"o padrão de {chave} não vale: {padrao}")
        campo["padrao"] = padrao
        campos.append(campo)
    return campos


def validar(campo: dict, valor):
    """(True, valor arrumado) ou (False, motivo em português)."""
    tipo = campo["tipo"]
    if tipo == "escolha":
        valor = str(valor)
        if valor not in [o["valor"] for o in campo["opcoes"]]:
            return False, "escolha uma das opções"
        return True, valor
    if tipo == "liga_desliga":
        return (True, valor) if isinstance(valor, bool) else (False, "é sim ou não")
    if tipo == "texto":
        if not isinstance(valor, str):
            return False, "é um texto"
        valor = valor.strip()
        if len(valor) > campo.get("maximo", 500):
            return False, f"no máximo {campo.get('maximo', 500)} letras"
        return True, valor
    if tipo == "numero":
        if isinstance(valor, str):
            try:
                valor = float(valor.replace(",", "."))
            except ValueError:
                return False, "é um número"
        if isinstance(valor, bool) or not isinstance(valor, (int, float)):
            return False, "é um número"
        if campo.get("inteiro"):
            if valor != int(valor):
                return False, "é um número inteiro"
            valor = int(valor)
        if campo.get("minimo") is not None and valor < campo["minimo"]:
            return False, f"o mínimo é {campo['minimo']}"
        if campo.get("maximo") is not None and valor > campo["maximo"]:
            return False, f"o máximo é {campo['maximo']}"
        return True, valor
    if tipo == "hora":
        if not isinstance(valor, str) or not HORA.fullmatch(valor.strip()):
            return False, "use HH:MM (ex.: 07:30)"
        return True, valor.strip()
    return False, "login não fica nas configurações"


def valores(schema: list, salvos) -> dict:
    """Padrões + o que foi salvo (o que não vale mais volta ao padrão). Sem os logins."""
    salvos = salvos if isinstance(salvos, dict) else {}
    saida = {}
    for campo in schema:
        if campo["tipo"] == "login":
            continue
        ok, v = validar(campo, salvos[campo["chave"]]) if campo["chave"] in salvos else (False, None)
        saida[campo["chave"]] = v if ok else campo["padrao"]
    return saida


def conferir(schema: list, novos: dict) -> tuple:
    """Confere o que o app quer salvar. (valores arrumados, {chave: erro})."""
    por_chave = {c["chave"]: c for c in schema if c["tipo"] != "login"}
    certos, erros = {}, {}
    for chave, v in (novos or {}).items():
        campo = por_chave.get(chave)
        if campo is None:
            continue
        ok, arrumado = validar(campo, v)
        if ok:
            certos[chave] = arrumado
        else:
            erros[chave] = f"{campo['titulo']}: {arrumado}"
    return certos, erros

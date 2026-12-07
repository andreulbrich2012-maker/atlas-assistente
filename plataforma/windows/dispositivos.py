"""Windows: saídas de som (Core Audio), Bluetooth (BluetoothAPIs), impressora (spooler, pelo
PowerShell) e scanner (WIA). Nada pede administrador.

Bluetooth: o Windows não tem "conectar" para fone/caixa; o jeito que funciona é desligar e
ligar de novo o serviço de áudio do aparelho pareado (BluetoothSetServiceState), que faz o
Windows conectar. Desconectar desliga esse serviço (ligar de novo reconecta).
"""
import ctypes
import ctypes.wintypes as wt
import json
import logging
import uuid
from pathlib import Path

from plataforma.windows.sistema import powershell

log = logging.getLogger("atlas.dispositivos")


# ---------------------------------------------------------------- som (Core Audio)
def _politica():
    """IPolicyConfig (o que o próprio Windows usa para trocar a saída padrão)."""
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT

    class IPolicyConfig(comtypes.IUnknown):
        _iid_ = GUID("{f8679f50-850a-41cf-9c72-430f290290c8}")
        _methods_ = [COMMETHOD([], HRESULT, f"Reservado{i}") for i in range(10)] + [
            COMMETHOD([], HRESULT, "SetDefaultEndpoint",
                      (["in"], wt.LPCWSTR, "id"), (["in"], ctypes.c_int, "papel")),
        ]

    return comtypes.CoCreateInstance(GUID("{870af99c-171d-4f9e-af0d-e63df40c2bc9}"),
                                     IPolicyConfig, comtypes.CLSCTX_ALL)


def saidas_de_som() -> list:
    from pycaw.pycaw import AudioUtilities
    enum = AudioUtilities.GetDeviceEnumerator()
    try:
        padrao = enum.GetDefaultAudioEndpoint(0, 1).GetId()        # eRender, eMultimedia
    except Exception:          # noqa: BLE001
        padrao = ""
    saidas = []
    colecao = enum.EnumAudioEndpoints(0, 1)                        # eRender, ATIVOS
    for i in range(colecao.GetCount()):
        dev = colecao.Item(i)
        id_ = dev.GetId()
        nome = AudioUtilities.CreateDevice(dev).FriendlyName or id_
        saidas.append({"id": id_, "nome": nome, "padrao": id_ == padrao})
    return saidas


def definir_saida(id_: str) -> None:
    politica = _politica()
    for papel in (0, 1, 2):                    # console, multimídia, comunicação
        politica.SetDefaultEndpoint(id_, papel)


# ---------------------------------------------------------------- Bluetooth
class _SYSTEMTIME(ctypes.Structure):
    _fields_ = [(n, wt.WORD) for n in ("ano", "mes", "dia_semana", "dia", "hora", "minuto",
                                       "segundo", "ms")]


class _INFO(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("Address", ctypes.c_ulonglong), ("ulClassofDevice", wt.ULONG),
                ("fConnected", wt.BOOL), ("fRemembered", wt.BOOL), ("fAuthenticated", wt.BOOL),
                ("stLastSeen", _SYSTEMTIME), ("stLastUsed", _SYSTEMTIME),
                ("szName", wt.WCHAR * 248)]


class _BUSCA(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("fReturnAuthenticated", wt.BOOL),
                ("fReturnRemembered", wt.BOOL), ("fReturnUnknown", wt.BOOL),
                ("fReturnConnected", wt.BOOL), ("fIssueInquiry", wt.BOOL),
                ("cTimeoutMultiplier", ctypes.c_ubyte), ("hRadio", wt.HANDLE)]


# serviços de áudio: fone/caixa (A2DP) e viva-voz (HFP)
SERVICOS_AUDIO = [uuid.UUID("0000110b-0000-1000-8000-00805f9b34fb"),
                  uuid.UUID("0000111e-0000-1000-8000-00805f9b34fb")]


def _api():
    return ctypes.WinDLL("BluetoothAPIs.dll")


def _todos() -> list:
    api = _api()
    busca = _BUSCA(ctypes.sizeof(_BUSCA), True, True, False, True, False, 0, None)
    info = _INFO()
    info.dwSize = ctypes.sizeof(_INFO)
    api.BluetoothFindFirstDevice.restype = wt.HANDLE
    h = api.BluetoothFindFirstDevice(ctypes.byref(busca), ctypes.byref(info))
    achados = []
    if not h:
        return achados
    try:
        while True:
            copia = _INFO()
            ctypes.memmove(ctypes.byref(copia), ctypes.byref(info), ctypes.sizeof(_INFO))
            achados.append(copia)
            if not api.BluetoothFindNextDevice(wt.HANDLE(h), ctypes.byref(info)):
                break
    finally:
        api.BluetoothFindDeviceClose(wt.HANDLE(h))
    return achados


def _mac(endereco: int) -> str:
    return ":".join(f"{(endereco >> (8 * i)) & 0xFF:02X}" for i in range(5, -1, -1))


def _achar(mac: str):
    return next((i for i in _todos() if _mac(i.Address) == mac.upper()), None)


def bluetooth_pareados() -> list:
    try:
        return [{"mac": _mac(i.Address), "nome": i.szName} for i in _todos()
                if i.fRemembered or i.fAuthenticated]
    except OSError as e:
        log.info("Bluetooth: %s", e)
        return []


def bluetooth_conectado(mac: str) -> bool:
    info = _achar(mac)
    return bool(info and info.fConnected)


def _servicos(info, ligar: bool):
    api = _api()
    for servico in SERVICOS_AUDIO:
        guid = (ctypes.c_byte * 16).from_buffer_copy(servico.bytes_le)
        api.BluetoothSetServiceState(None, ctypes.byref(info), ctypes.byref(guid),
                                     1 if ligar else 0)


def bluetooth_conectar(mac: str, tempo: float = 15) -> None:
    import time
    info = _achar(mac)
    if info is None:
        return
    _servicos(info, False)
    _servicos(info, True)
    fim = time.monotonic() + tempo
    while time.monotonic() < fim and not bluetooth_conectado(mac):
        time.sleep(1.0)


def bluetooth_desconectar(mac: str) -> None:
    info = _achar(mac)
    if info is not None:
        _servicos(info, False)


# ---------------------------------------------------------------- impressora
def _ps_json(script: str, tempo: float = 15, env: dict | None = None):
    r = powershell(script + " | ConvertTo-Json -Compress", tempo, env)
    try:
        dados = json.loads(r.stdout or "null")
    except ValueError:
        return []
    if dados is None:
        return []
    return dados if isinstance(dados, list) else [dados]


def impressoras() -> tuple:
    lista = _ps_json("Get-CimInstance Win32_Printer | Select-Object Name, Default, "
                     "WorkOffline, PrinterStatus")
    saida, padrao = [], ""
    for p in lista:
        nome = p.get("Name") or ""
        if not nome:
            continue
        saida.append({"nome": nome, "pronta": not p.get("WorkOffline") and p.get("PrinterStatus") != 7})
        if p.get("Default"):
            padrao = nome
    return saida, padrao


def imprimir(destino: str, arquivo, copias: int = 1) -> tuple:
    """Manda pelo programa que abre o arquivo ("Imprimir em" do Windows), uma vez por cópia."""
    script = ("$ErrorActionPreference='Stop'; for ($i=0; $i -lt [int]$env:ATLAS_COPIAS; $i++) {"
              " Start-Process -FilePath $env:ATLAS_ARQUIVO -Verb PrintTo"
              " -ArgumentList ('\"' + $env:ATLAS_IMPRESSORA + '\"') -WindowStyle Hidden }")
    r = powershell(script, 60, {"ATLAS_ARQUIVO": str(arquivo), "ATLAS_IMPRESSORA": destino,
                                "ATLAS_COPIAS": str(copias)})
    if r.returncode != 0 and Path(arquivo).suffix.lower() in (".png", ".jpg", ".jpeg"):
        # imagem sem programa com "Imprimir em": o visualizador de fotos imprime na padrão
        r = powershell("Start-Process -FilePath $env:ATLAS_ARQUIVO -Verb Print", 60,
                       {"ATLAS_ARQUIVO": str(arquivo)})
    return (r.returncode == 0, (r.stderr or "").strip()[-300:])


def fila_impressao(nome: str) -> list:
    return [str(t.get("DocumentName") or "") for t in
            _ps_json("Get-PrintJob -PrinterName $env:ATLAS_IMPRESSORA | Select-Object DocumentName",
                     10, {"ATLAS_IMPRESSORA": nome})]


def precisa_pdf(extensao: str) -> bool:
    return False                 # o Word/LibreOffice do Windows imprime o arquivo direto


# ---------------------------------------------------------------- scanner (WIA)
def scanners() -> list:
    return [str(s.get("nome") or "") for s in _ps_json(
        "$m = New-Object -ComObject WIA.DeviceManager; $m.DeviceInfos | Where-Object { $_.Type -eq 1 }"
        " | ForEach-Object { [pscustomobject]@{ nome = $_.Properties.Item('Name').Value } }", 20)]


_FORMATOS = {"png": "{B96B3CAF-0728-11D3-9D7B-0000F81EF32E}",
             "jpeg": "{B96B3CAE-0728-11D3-9D7B-0000F81EF32E}"}


def _png_para_pdf(png: Path, pdf: Path, dpi: int):
    """Uma página de PDF com a imagem escaneada (pelo Qt, que o Atlas já tem)."""
    from PySide6.QtCore import QMarginsF, QSizeF
    from PySide6.QtGui import QGuiApplication, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter
    if QGuiApplication.instance() is None:
        _png_para_pdf.app = QGuiApplication([])
    img = QImage(str(png))
    escritor = QPdfWriter(str(pdf))
    escritor.setResolution(dpi)
    escritor.setPageSize(QPageSize(QSizeF(img.width() / dpi * 25.4, img.height() / dpi * 25.4),
                                   QPageSize.Millimeter))
    escritor.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
    pintor = QPainter(escritor)
    pintor.drawImage(0, 0, img)
    pintor.end()


def escanear(aparelho: str, formato: str, resolucao: str, destino) -> tuple:
    destino = Path(destino)
    imagem = destino.with_suffix(".png") if formato == "pdf" else destino
    script = (
        "$ErrorActionPreference='Stop'; $m = New-Object -ComObject WIA.DeviceManager;"
        " $info = $m.DeviceInfos | Where-Object { $_.Type -eq 1 -and"
        " $_.Properties.Item('Name').Value -eq $env:ATLAS_SCANNER } | Select-Object -First 1;"
        " $d = $info.Connect(); $item = $d.Items.Item(1);"
        " foreach ($p in 6147, 6148) { try { $item.Properties.Item(\"$p\").Value ="
        " [int]$env:ATLAS_DPI } catch {} };"
        " $img = $item.Transfer($env:ATLAS_FORMATO); $img.SaveFile($env:ATLAS_DESTINO)")
    r = powershell(script, 110, {"ATLAS_SCANNER": aparelho, "ATLAS_DPI": resolucao,
                                 "ATLAS_FORMATO": _FORMATOS["jpeg" if formato == "jpeg" else "png"],
                                 "ATLAS_DESTINO": str(imagem)})
    if r.returncode != 0 or not imagem.is_file():
        return False, (r.stderr or "").strip()[-300:]
    if formato == "pdf":
        try:
            _png_para_pdf(imagem, destino, int(resolucao or 300))
        finally:
            imagem.unlink(missing_ok=True)
    return destino.is_file(), ""

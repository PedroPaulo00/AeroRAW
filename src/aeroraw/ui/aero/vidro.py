"""Vidro da moldura: os três modos, quando ele não pode ser usado e as chamadas ao Windows (D-39).

A escolha do usuário nunca é alterada aqui: ``modo_efetivo`` diz o que dá para mostrar AGORA e por quê.
Nada lê nem escreve no registro do Windows: a preferência de transparência vem da API oficial
(``UISettings.AdvancedEffectsEnabled``).

O desfoque usa ``SetWindowCompositionAttribute``, que a Microsoft não documenta. Se ela faltar ou
recusar, a moldura fica translúcida sem desfoque, que não depende de nada disso.
"""
from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from functools import lru_cache

log = logging.getLogger("aeroraw.interface")

DESFOQUE, TRANSLUCIDO, OPACO = "desfoque", "translucido", "opaco"
MODOS = {DESFOQUE: "Vidro com desfoque", TRANSLUCIDO: "Vidro sem desfoque", OPACO: "Opaco"}

MOTIVO_TEMA = "O tema Simplificado usa sempre a moldura opaca."
MOTIVO_CONTRASTE = "O modo de alto contraste do Windows está ligado."
MOTIVO_TRANSPARENCIA = ("Os efeitos de transparência estão desligados no Windows "
                        "(Configurações > Personalização > Cores).")
MOTIVO_REMOTO = "A moldura fica opaca na Área de Trabalho Remota."
MOTIVO_BATERIA = "A economia de bateria do Windows está ligada."

_SPI_GETHIGHCONTRAST, _HCF_HIGHCONTRASTON, _SM_REMOTESESSION = 0x0042, 0x1, 0x1000
_COINIT_APARTMENTTHREADED = 2
_WCA_ACCENT_POLICY, _ACCENT_DESLIGADO, _ACCENT_DESFOQUE = 19, 0, 3
_DWM_BB_LIGAR_COM_REGIAO = 0x1 | 0x2
_DWMWA_CANTOS, _CANTOS_PEQUENOS = 33, 3
_DWMWA_COR_DA_BORDA, _SEM_COR = 34, 0xFFFFFFFE


class _AltoContraste(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD), ("esquema", wintypes.LPWSTR)]


class _Energia(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_ubyte), ("bateria", ctypes.c_ubyte), ("percentual", ctypes.c_ubyte),
                ("economia", ctypes.c_ubyte), ("resta", wintypes.DWORD), ("total", wintypes.DWORD)]


class _Guid(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]


class _Accent(ctypes.Structure):
    _fields_ = [("estado", ctypes.c_int), ("opcoes", ctypes.c_int), ("cor", ctypes.c_uint), ("animacao", ctypes.c_int)]


class _DesfoqueAtras(ctypes.Structure):
    _fields_ = [("opcoes", wintypes.DWORD), ("ligar", wintypes.BOOL), ("regiao", wintypes.HRGN),
                ("ao_maximizar", wintypes.BOOL)]


class _Atributo(ctypes.Structure):
    _fields_ = [("atributo", ctypes.c_int), ("dados", ctypes.c_void_p), ("tamanho", ctypes.c_size_t)]


# ------------------------------------------------------------------ o que o Windows permite agora
def _metodo(objeto: ctypes.c_void_p, indice: int, *tipos):
    """Método ``indice`` da tabela de um objeto COM."""
    tabela = ctypes.cast(objeto, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *tipos)(tabela[indice])


@lru_cache(maxsize=1)
def _ui_settings() -> ctypes.c_void_p:
    """``IUISettings4`` do Windows (vive até o programa terminar). ``OSError`` se não existir.

    Chamar só da linha da interface. O Qt já inicia o COM nela; repetir é permitido e não faz mal.
    """
    combase, ole32 = ctypes.WinDLL("combase"), ctypes.WinDLL("ole32")
    ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
    combase.WindowsCreateString.argtypes = [wintypes.LPCWSTR, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p)]
    combase.WindowsDeleteString.argtypes = [ctypes.c_void_p]
    combase.RoActivateInstance.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    for funcao in (combase.WindowsCreateString, combase.RoActivateInstance, ole32.CLSIDFromString):
        funcao.restype = ctypes.HRESULT  # falha vira OSError
    classe = "Windows.UI.ViewManagement.UISettings"
    texto, objeto, resultado, iid = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p(), _Guid()
    combase.WindowsCreateString(classe, len(classe), ctypes.byref(texto))
    try:
        combase.RoActivateInstance(texto, ctypes.byref(objeto))
    finally:
        combase.WindowsDeleteString(texto)
    ole32.CLSIDFromString(ctypes.c_wchar_p("{52BB3002-919B-4D6B-9B78-8DD66FF4B93B}"), ctypes.byref(iid))
    _metodo(objeto, 0, ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p))(
        objeto, ctypes.byref(iid), ctypes.byref(resultado))
    return resultado


def transparencia_ligada() -> bool:
    """A opção "Efeitos de transparência" do Windows. Sem resposta, supõe ligada (o padrão dele)."""
    valor = ctypes.c_ubyte(1)
    try:
        servico = _ui_settings()
        _metodo(servico, 6, ctypes.POINTER(ctypes.c_ubyte))(servico, ctypes.byref(valor))
    except (AttributeError, OSError) as e:
        log.warning("Preferência de transparência do Windows indisponível: %s", e)
        return True
    return bool(valor.value)


def _alto_contraste() -> bool:
    dados = _AltoContraste(ctypes.sizeof(_AltoContraste))
    ok = ctypes.WinDLL("user32").SystemParametersInfoW(_SPI_GETHIGHCONTRAST, dados.cbSize, ctypes.byref(dados), 0)
    return bool(ok) and bool(dados.dwFlags & _HCF_HIGHCONTRASTON)


def _sessao_remota() -> bool:
    return bool(ctypes.WinDLL("user32").GetSystemMetrics(_SM_REMOTESESSION))


def _economia_de_bateria() -> bool:
    dados = _Energia()
    return bool(ctypes.WinDLL("kernel32").GetSystemPowerStatus(ctypes.byref(dados))) and dados.economia == 1


def modo_efetivo(escolhido: str, simplificado: bool) -> tuple[str, str]:
    """(modo que será mostrado, motivo da troca ou ""). Consultado ao abrir e quando o Windows avisa."""
    if escolhido == OPACO:
        return OPACO, ""
    for impede, motivo in ((lambda: simplificado, MOTIVO_TEMA), (_alto_contraste, MOTIVO_CONTRASTE),
                           (_sessao_remota, MOTIVO_REMOTO), (_economia_de_bateria, MOTIVO_BATERIA),
                           (lambda: not transparencia_ligada(), MOTIVO_TRANSPARENCIA)):
        if impede():
            return OPACO, motivo
    return escolhido, ""


# ------------------------------------------------------------------ efeitos na janela
def permitir_transparencia(hwnd: int) -> bool:
    """Faz o compositor respeitar a transparência da janela. Sem isto ele a mostra sobre PRETO.

    É a função documentada ``DwmEnableBlurBehindWindow`` com uma região vazia: nada é desfocado, só o
    canal de transparência passa a valer (medido: sem ela, a janela tem a mesma cor sobre fundo branco
    ou preto). Desligar o desfoque desfaz este efeito; por isso é chamada de novo depois.
    """
    gdi = ctypes.WinDLL("gdi32")
    gdi.CreateRectRgn.restype, gdi.DeleteObject.argtypes = wintypes.HRGN, [wintypes.HGDIOBJ]
    funcao = ctypes.WinDLL("dwmapi").DwmEnableBlurBehindWindow
    funcao.argtypes = [wintypes.HWND, ctypes.POINTER(_DesfoqueAtras)]
    regiao = gdi.CreateRectRgn(0, 0, -1, -1)
    try:
        return funcao(hwnd, ctypes.byref(_DesfoqueAtras(_DWM_BB_LIGAR_COM_REGIAO, True, regiao, False))) == 0
    finally:
        gdi.DeleteObject(regiao)


def desfocar_fundo(hwnd: int, ligar: bool) -> bool:
    """Pede (ou retira) o desfoque do que está atrás da janela. Devolve se o Windows aceitou.

    Aceitar não garante que o desfoque apareça: a função não é documentada, e o compositor pode
    ignorá-la. Por isso a legibilidade da moldura nunca depende dele.
    """
    politica = _Accent(_ACCENT_DESFOQUE if ligar else _ACCENT_DESLIGADO, 0, 0, 0)
    dados = _Atributo(_WCA_ACCENT_POLICY, ctypes.cast(ctypes.byref(politica), ctypes.c_void_p), ctypes.sizeof(politica))
    try:
        funcao = ctypes.WinDLL("user32").SetWindowCompositionAttribute
    except AttributeError:
        return False
    funcao.argtypes = [wintypes.HWND, ctypes.POINTER(_Atributo)]
    aceito = bool(funcao(hwnd, ctypes.byref(dados)))
    if not ligar:
        permitir_transparencia(hwnd)
    return aceito


def ajustar_contorno(hwnd: int) -> bool:
    """Windows 11: cantos pequenos e sem a borda do sistema (a moldura desenha a dela).

    Devolve se os cantos são arredondados pelo Windows; no 10 não são, e a moldura fica reta.
    """
    definir = ctypes.WinDLL("dwmapi").DwmSetWindowAttribute
    definir.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    cantos, cor = ctypes.c_int(_CANTOS_PEQUENOS), wintypes.DWORD(_SEM_COR)
    arredondada = definir(hwnd, _DWMWA_CANTOS, ctypes.byref(cantos), 4) == 0
    definir(hwnd, _DWMWA_COR_DA_BORDA, ctypes.byref(cor), 4)
    return arredondada

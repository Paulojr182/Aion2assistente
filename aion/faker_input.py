"""Foreground mouse input through the locally installed FakerInput device."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import time


def press_key(hwnd, usage, library, *, modifiers=0, duration=.12, stop_when=None):
    if not 0 < duration <= 3:
        raise ValueError('Duracao de tecla fora do limite.')
    dll = c.CDLL(str(Path(library).resolve()))
    ptr, byte = c.c_void_p, c.c_ubyte
    dll.fakerinput_alloc.restype = ptr
    dll.fakerinput_connect.argtypes = (ptr,)
    dll.fakerinput_connect.restype = c.c_bool
    dll.fakerinput_disconnect.argtypes = (ptr,)
    dll.fakerinput_free.argtypes = (ptr,)
    keyboard = dll.fakerinput_update_keyboard
    keyboard.argtypes, keyboard.restype = (ptr, byte, c.POINTER(byte)), c.c_bool
    user32 = c.WinDLL('user32')
    user32.GetForegroundWindow.restype = w.HWND
    client = dll.fakerinput_alloc()
    if not client:
        raise RuntimeError('Cliente FakerInput indisponivel.')
    connected = False
    try:
        connected = dll.fakerinput_connect(client)
        if not connected or user32.GetForegroundWindow() != hwnd:
            raise RuntimeError('FakerInput indisponivel ou jogo fora de foco.')
        try:
            if not keyboard(client, modifiers, (byte * 6)(usage)):
                raise RuntimeError('O FakerInput recusou a tecla.')
            until = time.monotonic() + duration
            while time.monotonic() < until:
                if user32.GetForegroundWindow() != hwnd:
                    raise RuntimeError('O jogo perdeu o foco durante a tecla.')
                time.sleep(min(.05, max(0, until - time.monotonic())))
                if stop_when is not None and stop_when():
                    break
        finally:
            if not keyboard(client, 0, (byte * 6)()):
                raise RuntimeError('O FakerInput nao confirmou a liberacao da tecla.')
    finally:
        if connected:
            dll.fakerinput_disconnect(client)
        dll.fakerinput_free(client)


def right_click(hwnd, x, y, library, *, button_mask=2):
    if button_mask not in (1, 2):
        raise ValueError('Botao de mouse invalido.')
    path = Path(library).resolve()
    if not path.is_file():
        raise RuntimeError('Cliente local do FakerInput indisponivel.')
    dll = c.CDLL(str(path))

    def bind(name, types, result):
        function = getattr(dll, 'fakerinput_' + name)
        function.argtypes, function.restype = types, result
        return function

    ptr, byte = c.c_void_p, c.c_ubyte
    allocate = bind('alloc', (), ptr)
    connect = bind('connect', (ptr,), c.c_bool)
    disconnect = bind('disconnect', (ptr,), None)
    free = bind('free', (ptr,), None)
    move = bind('update_absolute_mouse', (ptr, byte, c.c_ushort, c.c_ushort, byte, byte), c.c_bool)
    button = bind('update_relative_mouse', (ptr, byte, c.c_short, c.c_short, byte, byte), c.c_bool)
    user32 = c.WinDLL('user32', use_last_error=True)
    user32.GetForegroundWindow.restype = w.HWND
    user32.GetCursorPos.argtypes = (c.POINTER(w.POINT),)
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = (w.POINT,), w.HWND
    user32.GetAncestor.argtypes, user32.GetAncestor.restype = (w.HWND, w.UINT), w.HWND
    width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    if width <= 1 or height <= 1 or not (0 <= x < width and 0 <= y < height):
        raise RuntimeError('O destino precisa estar no monitor principal.')
    if user32.GetForegroundWindow() != hwnd or user32.GetAncestor(user32.WindowFromPoint(w.POINT(x, y)), 2) != hwnd:
        raise RuntimeError('O destino nao esta na janela do jogo em primeiro plano.')

    client = allocate()
    if not client:
        raise RuntimeError('Nao foi possivel criar o cliente FakerInput.')
    connected = False
    try:
        connected = connect(client)
        if not connected:
            raise RuntimeError('Nao foi possivel conectar ao dispositivo FakerInput.')
        if user32.GetForegroundWindow() != hwnd:
            raise RuntimeError('O jogo perdeu o foco antes da marcacao.')
        if not move(client, 0, round(x * 32767 / (width - 1)), round(y * 32767 / (height - 1)), 0, 0):
            raise RuntimeError('O FakerInput recusou o movimento do cursor.')
        time.sleep(.15)
        cursor = w.POINT()
        if (not user32.GetCursorPos(c.byref(cursor)) or abs(cursor.x - x) > 2 or abs(cursor.y - y) > 2
                or user32.GetForegroundWindow() != hwnd
                or user32.GetAncestor(user32.WindowFromPoint(cursor), 2) != hwnd):
            raise RuntimeError('O cursor nao chegou ao destino na janela do jogo.')
        try:
            if not button(client, button_mask, 0, 0, 0, 0):
                raise RuntimeError('O FakerInput recusou o clique.')
            time.sleep(.12)
        finally:
            if not button(client, 0, 0, 0, 0, 0):
                raise RuntimeError('O FakerInput nao confirmou a liberacao do botao.')
    finally:
        if connected:
            disconnect(client)
        free(client)


def tilt_camera(hwnd, dy, library):
    if not -120 <= dy <= 120 or dy == 0:
        raise ValueError('Ajuste de camera fora do limite.')
    dll = c.CDLL(str(Path(library).resolve()))
    ptr, byte = c.c_void_p, c.c_ubyte
    dll.fakerinput_alloc.restype = ptr
    dll.fakerinput_connect.argtypes, dll.fakerinput_connect.restype = (ptr,), c.c_bool
    dll.fakerinput_disconnect.argtypes, dll.fakerinput_disconnect.restype = (ptr,), None
    dll.fakerinput_free.argtypes, dll.fakerinput_free.restype = (ptr,), None
    mouse = dll.fakerinput_update_relative_mouse
    mouse.argtypes = (ptr, byte, c.c_short, c.c_short, byte, byte)
    mouse.restype = c.c_bool
    user32 = c.WinDLL('user32')
    user32.GetForegroundWindow.restype = w.HWND
    client = dll.fakerinput_alloc()
    if not client:
        raise RuntimeError('Cliente FakerInput indisponivel.')
    connected = False
    try:
        connected = dll.fakerinput_connect(client)
        if not connected or user32.GetForegroundWindow() != hwnd:
            raise RuntimeError('Ajuste de camera cancelado por falta de foco ou conexao.')
        if not mouse(client, 0, 0, dy, 0, 0):
            raise RuntimeError('FakerInput recusou o ajuste de camera.')
    finally:
        if connected:
            dll.fakerinput_disconnect(client)
        dll.fakerinput_free(client)

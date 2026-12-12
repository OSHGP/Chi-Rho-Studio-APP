"""Optional xdg-activation v1 token handoff using libwayland's stable C ABI.

Qt owns its display and reads the socket. We own only a registry, activation
objects and a separate event queue, dispatched nonblocking on the GUI thread.
No Qt private ABI, compositor commands, additional connection or socket reads.
Protocol: wayland-protocols/staging/xdg-activation/xdg-activation-v1.xml.
"""
from __future__ import annotations

import ctypes as C
import ctypes.util
import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QGuiApplication

from .presentation_activation import APP_ID


class Interface(C.Structure):
    pass


class Message(C.Structure):
    _fields_ = [("name", C.c_char_p), ("signature", C.c_char_p),
                ("types", C.POINTER(C.POINTER(Interface)))]


Interface._fields_ = [("name", C.c_char_p), ("version", C.c_int),
    ("method_count", C.c_int), ("methods", C.POINTER(Message)),
    ("event_count", C.c_int), ("events", C.POINTER(Message))]


class Argument(C.Union):
    _fields_ = [("u", C.c_uint32), ("s", C.c_char_p), ("o", C.c_void_p)]


class WaylandActivation(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        native = QGuiApplication.instance().nativeInterface()
        if not all(hasattr(native, name) for name in ("display", "lastInputSeat", "lastInputSerial")):
            raise RuntimeError("Qt does not expose Wayland input identity")
        self.native = native
        self.display = int(native.display())
        self.lib = lib = C.CDLL(C.util.find_library("wayland-client") or "libwayland-client.so.0")
        functions = {
            "wl_display_create_queue": ([C.c_void_p], C.c_void_p),
            "wl_display_dispatch_queue_pending": ([C.c_void_p, C.c_void_p], C.c_int),
            "wl_display_flush": ([C.c_void_p], C.c_int),
            "wl_proxy_create_wrapper": ([C.c_void_p], C.c_void_p),
            "wl_proxy_wrapper_destroy": ([C.c_void_p], None),
            "wl_proxy_set_queue": ([C.c_void_p, C.c_void_p], None),
            "wl_proxy_destroy": ([C.c_void_p], None),
            "wl_event_queue_destroy": ([C.c_void_p], None),
            "wl_proxy_add_listener": ([C.c_void_p, C.c_void_p, C.c_void_p], C.c_int),
            "wl_proxy_marshal_array_flags": ([C.c_void_p, C.c_uint32, C.POINTER(Interface),
                C.c_uint32, C.c_uint32, C.POINTER(Argument)], C.c_void_p),
        }
        for name, (args, result) in functions.items():
            function = getattr(lib, name)
            function.argtypes, function.restype = args, result
        self._storage = []
        seat = Interface.in_dll(lib, "wl_seat_interface")
        surface = Interface.in_dll(lib, "wl_surface_interface")
        self.activation_interface = Interface(b"xdg_activation_v1", 1)
        self.token_interface = Interface(b"xdg_activation_token_v1", 1)

        def messages(specs):
            entries = []
            for name, signature, types in specs:
                refs = (C.POINTER(Interface) * len(types))(
                    *[C.pointer(item) if item is not None else None for item in types])
                self._storage.append(refs)
                entries.append(Message(name, signature, refs))
            array = (Message * len(entries))(*entries)
            self._storage.append(array)
            return array

        self.activation_interface.method_count = 3
        self.activation_interface.methods = messages([(b"destroy", b"", []),
            (b"get_activation_token", b"n", [self.token_interface]),
            (b"activate", b"so", [None, surface])])
        self.token_interface.method_count = 5
        self.token_interface.methods = messages([(b"set_serial", b"uo", [None, seat]),
            (b"set_app_id", b"s", [None]), (b"set_surface", b"o", [surface]),
            (b"commit", b"", []), (b"destroy", b"", [])])
        self.token_interface.event_count = 1
        self.token_interface.events = messages([(b"done", b"s", [None])])
        self.queue = lib.wl_display_create_queue(self.display)
        if not self.queue:
            raise RuntimeError("Cannot create Wayland activation queue")
        self.activation = self.registry = None
        self.pending = None
        self.tokens = {}
        self.closed = False
        self._global = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_uint32,
                                  C.c_char_p, C.c_uint32)(self._global_added)
        self._removed = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_uint32)(self._global_removed)
        self._registry_listener = (C.c_void_p * 2)(C.cast(self._global, C.c_void_p),
                                                  C.cast(self._removed, C.c_void_p))
        self._done = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_char_p)(self._token_done)
        self._token_listener = (C.c_void_p * 1)(C.cast(self._done, C.c_void_p))
        registry_interface = Interface.in_dll(lib, "wl_registry_interface")
        wrapper = lib.wl_proxy_create_wrapper(self.display)
        lib.wl_proxy_set_queue(wrapper, self.queue)
        self.registry = self._call(wrapper, 1, [Argument(o=None)], registry_interface)
        lib.wl_proxy_wrapper_destroy(wrapper)
        lib.wl_proxy_add_listener(self.registry, self._registry_listener, None)
        lib.wl_display_flush(self.display)
        self.timer = QTimer(self)
        self.timer.setInterval(10)
        self.timer.timeout.connect(self._pump)
        self.timer.start()

    def _call(self, proxy, opcode, args=(), interface=None, destroy=False):
        values = (Argument * len(args))(*args)
        return self.lib.wl_proxy_marshal_array_flags(proxy, opcode,
            C.pointer(interface) if interface is not None else None, 1,
            1 if destroy else 0, values)

    def _global_added(self, data, registry, name, interface, version):
        if interface == b"xdg_activation_v1" and self.activation is None:
            self.activation = self._call(registry, 0, [Argument(u=name),
                Argument(s=interface), Argument(u=1), Argument(o=None)], self.activation_interface)
            self._global_name = name

    def _global_removed(self, data, registry, name):
        if name == getattr(self, "_global_name", None) and self.activation:
            self._call(self.activation, 0, destroy=True)
            self.activation = None

    def request(self, callback):
        # New explicit clicks supersede old requests; none are replayed later.
        self._discard_tokens()
        self.pending = None
        seat = self.native.lastInputSeat()
        serial = self.native.lastInputSerial()
        if self.closed or not self.activation or not seat or not serial:
            callback("")
            return
        self.pending = (callback, time.monotonic() + 0.5)
        self.timer.setInterval(10)
        token = self._call(self.activation, 1, [Argument(o=None)], self.token_interface)
        self.tokens[token] = True
        self.lib.wl_proxy_add_listener(token, self._token_listener, None)
        self._call(token, 0, [Argument(u=serial), Argument(o=int(seat))])
        self._call(token, 1, [Argument(s=APP_ID.encode("utf-8"))])
        self._call(token, 3)
        self.lib.wl_display_flush(self.display)

    def _token_done(self, data, proxy, token):
        if proxy not in self.tokens:
            return
        self._call(proxy, 4, destroy=True)
        self.tokens.pop(proxy, None)
        pending, self.pending = self.pending, None
        if pending is not None:
            pending[0](token.decode("utf-8") if token else "")

    def _discard_tokens(self):
        for proxy in self.tokens:
            self._call(proxy, 4, destroy=True)
        self.tokens.clear()

    def _pump(self):
        if self.closed:
            return
        result = self.lib.wl_display_dispatch_queue_pending(self.display, self.queue)
        if result < 0 or (self.pending and time.monotonic() >= self.pending[1]):
            pending, self.pending = self.pending, None
            self._discard_tokens()
            if pending is not None:
                pending[0]("")
        if self.pending is None:
            self.timer.setInterval(100)
        self.lib.wl_display_flush(self.display)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.pending = None
        self.timer.stop()
        self._discard_tokens()
        if self.activation:
            self._call(self.activation, 0, destroy=True)
        self.lib.wl_proxy_destroy(self.registry)
        self.lib.wl_event_queue_destroy(self.queue)
        self.lib.wl_display_flush(self.display)

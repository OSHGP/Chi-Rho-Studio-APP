"""Exercise the real libwayland ABI against a small local protocol fixture.

This validates registry binding, serial/app identity, token delivery, timeout
and teardown. It cannot establish a desktop compositor's focus policy.
"""
import ctypes as C
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch
from types import SimpleNamespace


def fixture():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from chi_rho_studio.wayland_activation import WaylandActivation, Interface, Argument, APP_ID
    app = QApplication.instance() or QApplication([])
    lib = C.CDLL("libwayland-client.so.0")
    lib.wl_display_connect_to_fd.argtypes = [C.c_int]
    lib.wl_display_connect_to_fd.restype = C.c_void_p
    lib.wl_display_roundtrip_queue.argtypes = [C.c_void_p, C.c_void_p]
    lib.wl_display_roundtrip_queue.restype = C.c_int
    lib.wl_display_disconnect.argtypes = [C.c_void_p]
    lib.wl_display_roundtrip.argtypes = [C.c_void_p]
    lib.wl_display_roundtrip.restype = C.c_int
    client, server = socket.socketpair()
    display = lib.wl_display_connect_to_fd(client.detach())
    assert display
    objects = {1: "display"}
    observations, errors = [], []
    suppress = [False]

    def string(value):
        data = value.encode() + b"\0"
        return struct.pack("=I", len(data)) + data + b"\0" * (-len(data) % 4)

    def read_string(data, offset):
        size = struct.unpack_from("=I", data, offset)[0]
        return data[offset + 4:offset + 3 + size].decode(), offset + 4 + ((size + 3) & ~3)

    def event(obj, opcode, data):
        server.sendall(struct.pack("=II", obj, ((len(data) + 8) << 16) | opcode) + data)

    def remove(obj):
        objects.pop(obj)
        event(1, 1, struct.pack("=I", obj))

    def serve():
        buffer = b""
        try:
            while True:
                chunk = server.recv(4096)
                if not chunk:
                    return
                buffer += chunk
                while len(buffer) >= 8:
                    obj, header = struct.unpack_from("=II", buffer)
                    size, opcode = header >> 16, header & 65535
                    if len(buffer) < size:
                        break
                    data, buffer = buffer[8:size], buffer[size:]
                    kind = objects[obj]
                    if kind == "display" and opcode == 1:
                        registry = struct.unpack("=I", data)[0]
                        objects[registry] = "registry"
                        event(registry, 0, struct.pack("=I", 7) + string("xdg_activation_v1") + struct.pack("=I", 1))
                    elif kind == "display" and opcode == 0:
                        callback = struct.unpack("=I", data)[0]
                        event(callback, 0, struct.pack("=I", 1))
                        event(1, 1, struct.pack("=I", callback))
                    elif kind == "registry" and opcode == 0:
                        interface, offset = read_string(data, 4)
                        version, new_id = struct.unpack_from("=II", data, offset)
                        objects[new_id] = "activation" if interface == "xdg_activation_v1" else "seat"
                    elif kind == "activation" and opcode == 1:
                        token = struct.unpack("=I", data)[0]
                        objects[token] = "token"
                    elif kind == "activation" and opcode == 0:
                        remove(obj)
                    elif kind == "token" and opcode == 0:
                        serial, seat_id = struct.unpack("=II", data)
                        assert objects[seat_id] == "seat"
                        observations.append(("serial", serial))
                    elif kind == "token" and opcode == 1:
                        value, _ = read_string(data, 0)
                        observations.append(("app", value))
                    elif kind == "token" and opcode == 3:
                        if not suppress[0]:
                            event(obj, 0, string("fixture-token"))
                    elif kind == "token" and opcode == 4:
                        remove(obj)
                    else:
                        raise AssertionError((kind, opcode))
        except (ConnectionResetError, BrokenPipeError):
            # wl_display_disconnect can close with unread delete_id events.
            pass
        except Exception as error:
            errors.append(repr(error))
        finally:
            server.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    native = SimpleNamespace(display=lambda: display, lastInputSerial=lambda: 123,
                             lastInputSeat=lambda: seat)
    with patch("chi_rho_studio.wayland_activation.QGuiApplication.instance",
               return_value=SimpleNamespace(nativeInterface=lambda: native)):
        provider = WaylandActivation()
    assert lib.wl_display_roundtrip_queue(display, provider.queue) >= 0
    seat_interface = Interface.in_dll(provider.lib, "wl_seat_interface")
    seat = provider._call(provider.registry, 0, [Argument(u=8), Argument(s=b"wl_seat"),
        Argument(u=1), Argument(o=None)], seat_interface)
    results = []
    provider.request(results.append)
    assert lib.wl_display_roundtrip_queue(display, provider.queue) >= 0
    assert results == ["fixture-token"], results
    assert ("serial", 123) in observations and ("app", APP_ID) in observations
    # A compositor that does not answer cannot accumulate callbacks or tokens.
    suppress[0] = True
    provider.request(results.append)
    assert lib.wl_display_roundtrip_queue(display, provider.queue) >= 0
    provider.pending = (provider.pending[0], 0)
    provider._pump()
    assert results == ["fixture-token", ""] and not provider.tokens
    provider.request(results.append)
    provider.lib.wl_proxy_destroy(seat)
    provider.close()
    provider.close()
    assert lib.wl_display_roundtrip(display) >= 0
    lib.wl_display_disconnect(display)
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert not errors, errors
    assert results == ["fixture-token", ""]
    print(json.dumps({"status": "passed", "serial": 123, "token": True,
                      "timeout": True, "close": True}))


class WaylandProtocolTests(unittest.TestCase):
    def test_real_libwayland_token_exchange_timeout_and_close(self):
        if not sys.platform.startswith("linux"):
            self.skipTest("Linux libwayland fixture")
        try:
            import PySide6
            C.CDLL("libwayland-client.so.0")
        except (ImportError, OSError):
            self.skipTest("PySide6 and libwayland are required")
        env = dict(os.environ)
        root = str(Path(__file__).resolve().parents[1])
        env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
        result = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--fixture"],
            capture_output=True, text=True, timeout=10, env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "passed")


if __name__ == "__main__":
    if "--fixture" in sys.argv:
        fixture()
    else:
        unittest.main()

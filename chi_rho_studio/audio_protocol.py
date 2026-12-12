"""Bounded, versioned CEF PCM framing, independent of Qt and OS audio mixers."""
from __future__ import annotations
import struct

HEADER = struct.Struct("<4sHHIIIIIIQQQ")
MAX_PAYLOAD = 2048 * 2 * 4
MAX_BUFFER = 256 * 1024


class ProtocolError(ValueError):
    pass


class Parser:
    def __init__(self):
        self.buffer = bytearray()
        self.sequence = 0

    def feed(self, data: bytes):
        if len(self.buffer) + len(data) > MAX_BUFFER:
            raise ProtocolError("PCM receive buffer exceeded its limit")
        self.buffer.extend(data)
        result = []
        while len(self.buffer) >= HEADER.size:
            magic, version, kind, rate, channels, frames, length, generation, reserved, seq, pts, dropped = HEADER.unpack_from(self.buffer)
            if magic != b"CRSA" or version != 1 or kind not in (1, 2, 3, 4):
                raise ProtocolError("Invalid PCM header")
            if rate != 48000 or channels != 2 or reserved != 0 or generation < 1:
                raise ProtocolError("Unsupported PCM format or generation")
            if length > MAX_PAYLOAD:
                raise ProtocolError("PCM payload exceeded its limit")
            if kind == 2:
                if not 1 <= frames <= 2048 or length != frames * channels * 4:
                    raise ProtocolError("Invalid PCM frame count")
            elif frames or length:
                raise ProtocolError("Control packet contains unexpected audio")
            if len(self.buffer) < HEADER.size + length:
                break
            if seq <= self.sequence:
                raise ProtocolError("PCM sequence moved backward")
            gap = self.sequence > 0 and seq != self.sequence + 1
            self.sequence = seq
            payload = bytes(self.buffer[HEADER.size:HEADER.size + length])
            del self.buffer[:HEADER.size + length]
            result.append({"kind": kind, "generation": generation, "frames": frames,
                           "payload": payload, "pts": pts, "dropped": dropped,
                           "gap": gap})
        return result

class SeekAudioGate:
    """Discard pre-seek PCM until the decoder reaches the requested position."""
    def __init__(self):
        self.target_us = None

    def seek(self, position_ms):
        self.target_us = max(0, int(position_ms)) * 1000

    def accepts(self, start_us, duration_us):
        if self.target_us is None:
            return True
        # Without timestamps we cannot safely identify pre-seek audio.
        if start_us < 0:
            return False
        end_us = start_us + max(0, duration_us)
        if end_us < self.target_us - 250000 or start_us > self.target_us + 500000:
            return False
        self.target_us = None
        return True

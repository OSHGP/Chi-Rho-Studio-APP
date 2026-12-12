#!/usr/bin/env python3
import os
import sys

# PyInstaller's windowed bootloader leaves these streams unset. The operator
# restart path flushes them, and Presentation runs through this entry point too.
if getattr(sys, "frozen", False):
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

from chi_rho_studio.main_window import run

if __name__ == "__main__":
    raise SystemExit(run())

"""Stub for pyworld: used only by training-time F0 extraction, never on the inference path.

Real pyworld needs a C++ toolchain on Windows; the dataset processor imports it at module
level, so this stub keeps that import working and fails loudly if the code is ever called.
"""


def _missing(*args, **kwargs):
    raise NotImplementedError('pyworld is stubbed out; F0 extraction is training-only')


harvest = _missing
dio = _missing
stonemask = _missing

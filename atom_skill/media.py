"""The old name of `atom_media.skill`, which the media Skills import. Nothing of it is loaded until a name is asked for, so Atom does not
depend on the media code by importing this package. It goes away when the media Factory brings its own helpers."""

import importlib


def __getattr__(name: str):  # type: ignore[no-untyped-def]
    return getattr(importlib.import_module("atom_media.skill"), name)

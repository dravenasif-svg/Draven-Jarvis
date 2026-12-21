"""Loads a slow module when it is first used, not when Jarvis starts."""
import importlib


class Lazy:
    def __init__(self, name, setup=None):
        self.__dict__.update(_name=name, _setup=setup, _mod=None)

    def _get(self):
        if self._mod is None:
            m = importlib.import_module(self._name)
            if self._setup:
                self._setup(m)
            self.__dict__["_mod"] = m
        return self._mod

    def __getattr__(self, key):
        return getattr(self._get(), key)

    def __setattr__(self, key, value):
        setattr(self._get(), key, value)

"""Provider registry: settings name a class path, this module loads it."""
from __future__ import annotations

import importlib

from .base import Provider, Request, Response, Usage, estimate_tokens

__all__ = ["Provider", "Request", "Response", "Usage", "estimate_tokens", "load_provider"]

_cache: dict[str, Provider] = {}


def load_provider(name: str, settings: dict) -> Provider:
    """Return the provider called `name` in settings["providers"], building it once."""
    if name in _cache:
        return _cache[name]
    try:
        entry = dict(settings["providers"][name])
    except KeyError as exc:
        known = ", ".join(sorted(settings.get("providers", {})))
        raise KeyError(f"No provider named {name!r} in settings. Known providers: {known}") from exc
    module_path, _, class_name = entry.pop("class").partition(":")
    cls = getattr(importlib.import_module(module_path), class_name)
    _cache[name] = cls(**entry)
    return _cache[name]

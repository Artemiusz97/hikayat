"""Backwards-compatible re-export shim for `content.module_proxy`."""
from __future__ import annotations

from content.module_proxy import (
    call_with_supported_kwargs,
    callable_accepts_kwarg,
    install_submodule_proxy,
    unwrap_callable_target,
)

__all__ = [
    "call_with_supported_kwargs",
    "callable_accepts_kwarg",
    "install_submodule_proxy",
    "unwrap_callable_target",
]

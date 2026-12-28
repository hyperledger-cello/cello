# SPDX-License-Identifier: Apache-2.0

import os
from typing import Optional

from runtime.base import RuntimeBackend
from runtime.docker import DockerRuntime
from runtime.kubernetes import KubernetesRuntime

_runtime_instance: Optional[RuntimeBackend] = None


def get_runtime(backend: Optional[str] = None) -> RuntimeBackend:
    """Return the configured RuntimeBackend instance.

    Selects the backend from the `backend` argument or the `CELLO_RUNTIME`
    environment variable (defaults to 'docker').
    """
    global _runtime_instance
    if backend is None and _runtime_instance is not None:
        return _runtime_instance

    selected = (backend or os.environ.get("CELLO_RUNTIME", "docker")).strip().lower()
    if selected == "docker":
        instance: RuntimeBackend = DockerRuntime()
    elif selected in ("kubernetes", "k8s"):
        instance = KubernetesRuntime()
    else:
        raise ValueError(f"Unsupported runtime backend: {selected!r}")

    if backend is None:
        _runtime_instance = instance
    return instance


def reset_runtime() -> None:
    """Clear the cached runtime instance (intended for tests)."""
    global _runtime_instance
    _runtime_instance = None

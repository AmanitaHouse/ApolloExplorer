#!/usr/bin/env python3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atestframework.adapt.builtins import ensure_builtin_adapters
from atestframework.adapt.registry import clear_adapter_registry, list_adapters

clear_adapter_registry()
ensure_builtin_adapters(force=True)
import ae_lifecycle_adapter  # noqa: F401
import ae_application_lifecycle_adapter  # noqa: F401

adapters = list_adapters()
print(adapters)
assert "ae_disposable_lifecycle" not in adapters, (
    "rejected legacy ae_disposable_lifecycle must remain disabled"
)
assert "ae_application_lifecycle" in adapters, (
    "ae_application_lifecycle must be registered"
)

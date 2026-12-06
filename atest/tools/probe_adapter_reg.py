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

print(list_adapters())

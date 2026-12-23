"""Tiny runner so the tests work as scripts and under pytest."""

import inspect
import sys


def run_all(namespace: dict) -> None:
    failed = 0
    for name, fn in sorted(namespace.items()):
        if name.startswith("test_") and inspect.isfunction(fn):
            try:
                fn()
            except Exception as err:  # noqa: BLE001
                failed += 1
                print(f"FAIL {name}: {err!r}")
    print("ok" if not failed else f"{failed} failed")
    sys.exit(1 if failed else 0)

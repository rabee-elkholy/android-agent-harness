"""Compatible facade for `pre_tool_safety.py` (implementation lives in `_safety`).
Includes HYDROGEN_ANTI_BURST_PACER (check_and_apply_hydrogen_burst_pacer) via _safety.audit_and_pacer.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _emit_fatal_deny(exc: BaseException) -> None:
    """Emit pure-ASCII fail-closed JSON on stdout (Antigravity CLI v1.5.25+ fails open on non-zero/invalid hook output)."""
    import json

    reason = f"Safety hook failed closed ({type(exc).__name__}: {exc})."
    sys.stdout.write(json.dumps({"decision": "deny", "reason": reason}) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    try:
        from _safety import engine as _engine

        _res = _engine.main()
        if isinstance(_res, int) and _res != 0:
            raise RuntimeError(f"non-zero engine return code: {_res}")
    except SystemExit as _se:
        if _se.code not in (None, 0):
            _emit_fatal_deny(_se)
        raise SystemExit(0)
    except BaseException as _exc:
        _emit_fatal_deny(_exc)
        raise SystemExit(0)
    raise SystemExit(0)
else:
    from _safety import engine as _engine

    sys.modules[__name__] = _engine

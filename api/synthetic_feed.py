"""Gerbang feed consent sintetis untuk demo capstone (CR Christ, Iterasi 1).

Feed sintetis hanya aktif bila `VTEKI_DEMO_SYNTHETIC_FEED=true` DAN tidak ada
environment produksi (`APP_ENV=production` atau `VERCEL_ENV=production`).
Di luar kondisi itu gerbang menutup (fail-closed) dan loader mengembalikan `None`.
"""

from __future__ import annotations

import os
from typing import Mapping, Optional

DEMO_FLAG_ENV = "VTEKI_DEMO_SYNTHETIC_FEED"
DEMO_FLAG_ALIASES = (DEMO_FLAG_ENV, "VTEKI_ALLOW_SYNTHETIC_DEMO")
PRODUCTION_ENV_VARS = ("APP_ENV", "VERCEL_ENV")
SIMULATED_LABEL = "Data Contoh / Simulasi Demo"


def _is_production(source: Mapping[str, str]) -> bool:
    return any(
        (source.get(name) or "").strip().lower() == "production"
        for name in PRODUCTION_ENV_VARS
    )


def synthetic_feed_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """True hanya untuk flag eksplisit `true` pada lingkungan non-produksi."""
    source = os.environ if env is None else env
    if _is_production(source):
        return False
    return any(
        (source.get(name) or "").strip().lower() == "true" for name in DEMO_FLAG_ALIASES
    )

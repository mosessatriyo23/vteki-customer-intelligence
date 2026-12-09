"""Gerbang feed consent sintetis untuk demo capstone (CR Christ, Iterasi 1).

Feed sintetis hanya aktif bila `VTEKI_DEMO_SYNTHETIC_FEED=true` (atau alias
`VTEKI_ALLOW_SYNTHETIC_DEMO=true`) DAN tidak ada environment produksi
(`APP_ENV=production` atau `VERCEL_ENV=production`).

Pengecualian eksplisit pemilik: deployment demo capstone di-host sebagai
Vercel *production*. Pemilik dapat membuka gerbang di sana hanya dengan
saklar terpisah `VTEKI_ALLOW_SYNTHETIC_DEMO_IN_PRODUCTION=true` di samping flag
demo. Saklar ini tidak membuka gerbang sendirian, nilai selain `true` tetap
menutup, dan label "Data Contoh / Simulasi Demo" serta audit CR-DEMO-01 tetap
berlaku. Di luar kondisi itu gerbang menutup (fail-closed) dan loader
mengembalikan `None`.
"""

from __future__ import annotations

import os
from typing import Mapping, Optional

DEMO_FLAG_ENV = "VTEKI_DEMO_SYNTHETIC_FEED"
DEMO_FLAG_ALIASES = (DEMO_FLAG_ENV, "VTEKI_ALLOW_SYNTHETIC_DEMO")
PRODUCTION_OVERRIDE_ENV = "VTEKI_ALLOW_SYNTHETIC_DEMO_IN_PRODUCTION"
PRODUCTION_ENV_VARS = ("APP_ENV", "VERCEL_ENV")
SIMULATED_LABEL = "Data Contoh / Simulasi Demo"


def _is_true(source: Mapping[str, str], name: str) -> bool:
    return (source.get(name) or "").strip().lower() == "true"


def _is_production(source: Mapping[str, str]) -> bool:
    return any(
        (source.get(name) or "").strip().lower() == "production"
        for name in PRODUCTION_ENV_VARS
    )


def synthetic_feed_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """True untuk flag demo eksplisit `true`; di produksi hanya dengan override pemilik."""
    source = os.environ if env is None else env
    demo_flag = any(_is_true(source, name) for name in DEMO_FLAG_ALIASES)
    if not demo_flag:
        return False
    if _is_production(source):
        return _is_true(source, PRODUCTION_OVERRIDE_ENV)
    return True

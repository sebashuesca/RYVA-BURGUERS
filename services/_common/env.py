"""Lectura tolerante de variables de entorno numéricas."""

import logging
import math
import os

logger = logging.getLogger("ryva.env")


def positive_float_env(name: str, default: float) -> float:
    """Número finito > 0 de la variable `name`; si falta o no vale, `default` (con warning si no vale)."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        logger.warning("%s inválido (%r); se usa %g", name, raw, default)
        return default
    return value

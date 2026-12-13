"""Categorías del maestro de ejercicios.

La categoría es texto libre del club (se edita en el maestro); esta lista es
el orden en que se muestran y la sugerencia para un ejercicio sin categoría
(importaciones y ejercicios anteriores al campo), deducida de su área, sus
etiquetas y su nombre.
"""
from __future__ import annotations

import re
import unicodedata

CATEGORIES = [
    "Activación y movilidad",
    "Fuerza tren inferior",
    "Fuerza tren superior",
    "Isometría",
    "Excéntrico e isoinercial",
    "Pliometría",
    "Core",
    "Acondicionamiento",
    "Carrera y velocidad",
    "Técnica con balón",
    "Evaluación",
    "Recuperación y terapia",
    "Podología",
]


def _n(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return s.lower()


def suggest(name: str, tags: list[str], area_names: list[str]) -> str:
    """Primera regla que calza. Devuelve "" si no hay pista."""
    nm, areas = _n(name), {_n(a) for a in area_names}
    t = {_n(x) for x in tags or []}
    has = lambda *ks: any(k in t for k in ks)  # noqa: E731
    # Por palabra: «tens» no debe calzar con «extensions».
    named = lambda *ks: any(re.search(rf"\b{re.escape(k)}", nm) for k in ks)  # noqa: E731

    if "podologia" in areas:
        return "Podología"
    if has("evaluacion") or nm.startswith("evaluacion"):
        return "Evaluación"
    if (areas & {"recuperacion", "masoterapia"} or has("recuperacion")
            or named("tens", "terapia manual", "crioterapia", "masaje", "presoterapia", "inmersion")):
        return "Recuperación y terapia"
    if has("balon", "tecnica"):
        return "Técnica con balón"
    if "cancha" in areas:
        return "Carrera y velocidad"
    if has("pliometria"):
        return "Pliometría"
    if has("activacion", "movilidad", "coordinacion"):
        return "Activación y movilidad"
    if has("aerobico", "intermitente", "anaerobico"):
        return "Acondicionamiento"
    if has("core"):
        return "Core"
    if has("isometrico") or named("isometric", "isohold", "iso "):
        return "Isometría"
    if has("excentrico", "isoinercial") or named("nordic", "nordico", "excentric"):
        return "Excéntrico e isoinercial"
    if has("tren superior"):
        return "Fuerza tren superior"
    if "gimnasio" in areas:
        return "Fuerza tren inferior"
    return ""


def ordered(names) -> list[str]:
    """Las categorías dadas en el orden de CATEGORIES; las propias del club al
    final, alfabéticas."""
    known = {c: i for i, c in enumerate(CATEGORIES)}
    return sorted({n for n in names if n}, key=lambda c: (known.get(c, len(CATEGORIES)), c.lower()))

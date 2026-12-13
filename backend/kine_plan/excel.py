"""Maestro de ejercicios ↔ Excel.

La planilla descargable y el importador comparten COLUMNS: no puede pasar que
la plantilla diga una cosa y el lector espere otra. Es la misma planilla que se
le mandó al club (Plantilla_Maestro_Ejercicios_Kine.xlsx), hoja «Ejercicios».
"""
from __future__ import annotations

import io
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from .categories import CATEGORIES, suggest
from .models import KineActivity

# (encabezado, atributo, obligatorio, ancho)
COLUMNS = [
    ("Nombre", "name", True, 30),
    ("Área", "areas", True, 16),
    ("Tipo de prescripción", "kind", True, 16),
    ("Categoría", "category", False, 22),
    ("Región / grupo muscular", "region", False, 22),
    ("Etiquetas", "tags", False, 26),
    ("Series", "sets", False, 9),
    ("Repeticiones", "reps", False, 12),
    ("Duración (min)", "duration_min", False, 11),
    ("Carga", "load", False, 10),
    ("Unidad de carga", "load_unit", False, 16),
    ("Descanso (seg)", "rest_sec", False, 11),
    ("Material", "equipment", False, 20),
    ("Indicaciones", "instructions", False, 36),
    ("Video / imagen (enlace)", "media_url", False, 26),
    ("Progresión más fácil", "easier", False, 24),
    ("Progresión más difícil", "harder", False, 24),
    ("Observaciones", "notes", False, 26),
]
KINDS = [k for k, _ in KineActivity.KIND_CHOICES]
UNITS = ["kg", "banda", "% peso corporal", "peso corporal", "sin carga", "otra"]


def norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return " ".join(s.lower().replace("*", "").split())


@dataclass
class Row:
    line: int
    data: dict
    errors: list[str] = field(default_factory=list)


def _int(v):
    if v in (None, ""):
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        raise ValueError("debe ser un número entero")


def _dec(v):
    if v in (None, ""):
        return None
    try:
        return Decimal(str(v).replace(",", "."))
    except InvalidOperation:
        raise ValueError("debe ser un número")


def parse(file_bytes: bytes, areas_by_name: dict) -> list[Row]:
    """Filas de la hoja «Ejercicios» (o la primera con un encabezado «Nombre»).
    Ignora las filas vacías y las de ejemplo ("EJEMPLO · …")."""
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
    sheets = [wb["Ejercicios"]] if "Ejercicios" in wb.sheetnames else wb.worksheets
    for ws in sheets:
        rows = list(ws.iter_rows(values_only=True))
        for hi, r in enumerate(rows[:10]):
            if r and norm(r[0]) == "nombre":
                header = [norm(c) for c in r]
                break
        else:
            continue
        idx = {}
        for title, attr, _, _ in COLUMNS:
            if norm(title) in header:
                idx[attr] = header.index(norm(title))
        out = []
        for n, r in enumerate(rows[hi + 1:], start=hi + 2):
            def get(attr):
                i = idx.get(attr)
                v = r[i] if i is not None and i < len(r) else None
                return v.strip() if isinstance(v, str) else v
            name = get("name")
            if not name or str(name).upper().startswith("EJEMPLO"):
                continue
            row = Row(line=n, data={"name": str(name)[:120]})
            area_names = [a for a in str(get("areas") or "").replace(";", ",").split(",") if a.strip()]
            area_ids = []
            for a in area_names:
                found = areas_by_name.get(norm(a))
                if found is None:
                    row.errors.append(f"área «{a.strip()}» no existe")
                else:
                    area_ids.append(found)
            if not area_names:
                row.errors.append("falta el área")
            row.data["areas"] = area_ids
            kind = norm(get("kind"))
            if kind not in KINDS:
                row.errors.append("tipo de prescripción debe ser series, tiempo o tarea")
            row.data["kind"] = kind
            for attr in ("region", "reps", "load_unit", "equipment", "instructions", "media_url",
                         "easier", "harder", "notes"):
                v = get(attr)
                row.data[attr] = "" if v is None else str(v)
            row.data["tags"] = [t.strip() for t in str(get("tags") or "").split(",") if t.strip()]
            # Sin categoría: la sugerida por área, etiquetas y nombre.
            row.data["category"] = (" ".join(str(get("category") or "").split())[:60]
                                    or suggest(row.data["name"], row.data["tags"], area_names))
            for attr, conv in (("sets", _int), ("rest_sec", _int), ("duration_min", _dec), ("load", _dec)):
                try:
                    row.data[attr] = conv(get(attr))
                except ValueError as e:
                    row.errors.append(f"{attr}: {e}")
            url = row.data["media_url"]
            if url and not url.lower().startswith(("http://", "https://")):
                row.data["media_url"] = "https://" + url
            out.append(row)
        return out
    raise ValueError("No encontré una hoja con la columna «Nombre» (usa la plantilla).")


def template_bytes(area_names: list[str]) -> bytes:
    """La planilla en blanco con los desplegables del club."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "Ejercicios"
    head = PatternFill("solid", fgColor="1F2937")
    for i, (title, _, req, width) in enumerate(COLUMNS, start=1):
        c = ws.cell(row=1, column=i, value=title + (" *" if req else ""))
        c.font = Font(name="Arial", bold=True, color="FFFFFF")
        c.fill = head
        ws.column_dimensions[get_column_letter(i)].width = width
    ex = ["EJEMPLO · Nórdico excéntrico", area_names[0] if area_names else "Gimnasio", "series",
          "Excéntrico e isoinercial",
          "Isquiotibiales", "prevención, fuerza excéntrica", 3, 6, None, None, "peso corporal", 90,
          "Banco nórdico", "Bajar en 4″ controlando la caída", "", "Nórdico asistido con banda",
          "Nórdico con chaleco", ""]
    for i, v in enumerate(ex, start=1):
        ws.cell(row=2, column=i, value=v).font = Font(name="Arial", italic=True, color="6B7280")
    ws.freeze_panes = "B2"
    lists = wb.create_sheet("Listas")
    for col, (title, vals) in enumerate((("Áreas", area_names), ("Tipo", KINDS), ("Unidad", UNITS),
                                     ("Categoría", CATEGORIES)), start=1):
        lists.cell(row=1, column=col, value=title).font = Font(name="Arial", bold=True)
        for j, v in enumerate(vals, start=2):
            lists.cell(row=j, column=col, value=v)
    # La categoría admite texto propio: el desplegable sólo sugiere.
    for col_idx, list_col, n, strict in ((2, "A", len(area_names), True), (3, "B", len(KINDS), True),
                                         (11, "C", len(UNITS), True), (4, "D", len(CATEGORIES), False)):
        if n == 0:
            continue
        dv = DataValidation(type="list", formula1=f"=Listas!${list_col}$2:${list_col}${n + 1}", allow_blank=True,
                            showErrorMessage=strict)
        L = get_column_letter(col_idx)
        dv.add(f"{L}2:{L}500")
        ws.add_data_validation(dv)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

"use client";

import React, { useId, useState } from "react";
import { CalendarRange } from "lucide-react";

import { ApiError } from "@/lib/api";
import styles from "./WidgetPeriod.module.css";

/** Filtro de fechas PROPIO de cada gráfico (visita U. de Chile, 2026-11).
 *
 *  Vive en el marco común de los widgets (SectionGroup / TeamReportSection),
 *  no en cada tipo de gráfico: así sirve para todos, también los que vengan.
 *  Al elegir un rango se pide al servidor SOLO ese gráfico con ese rango
 *  (`?widget=<id>&date_from&date_to` sobre el mismo endpoint del layout).
 *
 *  No se guarda: al recargar, o cuando cambian los filtros de la página
 *  (`resetKey`), el gráfico vuelve a su período de base.
 */

export interface WidgetPeriodConfig<W> {
  /** Trae UN widget resuelto con ese rango (null si ya no está). */
  fetchOne: (widgetId: string, dateFrom: string, dateTo: string) => Promise<W | null>;
  /** Qué muestra el gráfico sin filtro propio: "Todo el historial" / "Período del reporte". */
  baseLabel: string;
  /** Cambia cuando cambian los filtros de la página → se descarta el filtro propio. */
  resetKey: string;
  /** Tipos de gráfico donde un rango no tiene sentido (estado actual, acumulados). */
  skipChartTypes?: ReadonlySet<string>;
}

const PRESETS = [7, 30, 90, 180, 365];

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function fmt(day: string): string {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("es-CL", { day: "numeric", month: "short", year: "2-digit" });
}

interface Props<W extends { id: string; chart_type: string; title: string }> {
  widget: W;
  config?: WidgetPeriodConfig<W>;
  children: (widget: W) => React.ReactNode;
}

export default function WidgetPeriod<W extends { id: string; chart_type: string; title: string }>({
  widget, config, children,
}: Props<W>) {
  const id = useId();
  const [choice, setChoice] = useState("");          // "" | "7" … | "custom"
  const [range, setRange] = useState<{ from: string; to: string } | null>(null);
  const [draft, setDraft] = useState({ from: "", to: "" });
  const [override, setOverride] = useState<W | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Filtros de la página cambiaron → vuelve al período de base (patrón
  // "ajustar estado durante el render", sin efecto).
  const [prevKey, setPrevKey] = useState(config?.resetKey);
  if (config && prevKey !== config.resetKey) {
    setPrevKey(config.resetKey);
    setChoice("");
    setRange(null);
    setOverride(null);
    setError(null);
  }

  if (!config || config.skipChartTypes?.has(widget.chart_type)) return <>{children(widget)}</>;

  const apply = async (from: string, to: string) => {
    setRange({ from, to });
    setLoading(true);
    setError(null);
    try {
      const w = await config.fetchOne(widget.id, from, to);
      setOverride(w);
      if (!w) setError("Este gráfico ya no está en el panel.");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No se pudo cargar ese período.");
    } finally {
      setLoading(false);
    }
  };

  const onSelect = (value: string) => {
    setChoice(value);
    if (value === "") {
      setRange(null);
      setOverride(null);
      setError(null);
      return;
    }
    if (value === "custom") {
      const today = new Date();
      setDraft(range ?? { from: iso(new Date(today.getTime() - 29 * 86400000)), to: iso(today) });
      return;
    }
    const today = new Date();
    void apply(iso(new Date(today.getTime() - (Number(value) - 1) * 86400000)), iso(today));
  };

  const shown = override ?? widget;
  const label = range ? `${fmt(range.from)} – ${fmt(range.to)}` : config.baseLabel;

  return (
    <div className={styles.wrap}>
      <div className={styles.bar}>
        <CalendarRange size={13} aria-hidden="true" className={styles.icon} />
        <label className={styles.srOnly} htmlFor={`${id}-sel`}>Período de «{widget.title}»</label>
        <select
          id={`${id}-sel`}
          className={`${styles.select} ${range ? styles.selectOn : ""}`}
          value={choice}
          onChange={(e) => onSelect(e.target.value)}
          title={label}
        >
          <option value="">{config.baseLabel}</option>
          {PRESETS.map((d) => <option key={d} value={String(d)}>Últimos {d} días</option>)}
          <option value="custom">{choice === "custom" && range ? label : "Personalizado…"}</option>
        </select>
        {choice === "custom" && (
          <span className={styles.custom}>
            <input type="date" aria-label="Desde" value={draft.from} max={draft.to || undefined}
              onChange={(e) => setDraft((d) => ({ ...d, from: e.target.value }))} />
            <span aria-hidden="true">–</span>
            <input type="date" aria-label="Hasta" value={draft.to} min={draft.from || undefined}
              onChange={(e) => setDraft((d) => ({ ...d, to: e.target.value }))} />
            <button type="button" className={styles.apply}
              disabled={!draft.from || !draft.to || draft.from > draft.to || loading}
              onClick={() => apply(draft.from, draft.to)}>
              Aplicar
            </button>
          </span>
        )}
        {loading && <span className={styles.loading}>Cargando…</span>}
      </div>
      {error && <p className={styles.error} role="alert">{error}</p>}
      <div className={loading ? styles.dim : undefined}>{children(shown)}</div>
    </div>
  );
}

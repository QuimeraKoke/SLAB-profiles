"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";

import type { TeamBoxplotPayload, TeamBoxplotPlayer, TeamReportWidget } from "@/lib/types";
import styles from "./TeamBoxplot.module.css";

/** Boxplot por jugador: la caja es lo habitual de cada jugador en el período
 *  (Q1–Q3, mediana, bigotes de Tukey, atípicos) y el punto oscuro es su
 *  ÚLTIMA toma — "¿hoy está fuera de lo suyo?". Backend: dashboards/team_boxplot.py.
 *
 *  SVG propio: recharts no tiene boxplot. Se mide el ancho del contenedor y
 *  cada jugador tiene al menos MIN_BAND px; con muchos jugadores el gráfico
 *  se desplaza en horizontal en vez de apretarse.
 */

const MIN_BAND = 34;
const PAD = { top: 14, right: 12, bottom: 64, left: 52 };

const BOX_FILL = "#dbeafe";
const BOX_STROKE = "#3b82f6";
const MEDIAN = "#1d4ed8";
const LAST = "#0f172a";

function niceTicks(lo: number, hi: number, count = 5): number[] {
  const span = hi - lo || Math.abs(hi) || 1;
  const raw = span / count;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) ?? mag * 10;
  const out: number[] = [];
  for (let v = Math.floor(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(Number(v.toFixed(6)));
  return out;
}

function fmt(v: number): string {
  return Math.abs(v) >= 100 ? Math.round(v).toLocaleString("es-CL") : v.toLocaleString("es-CL", { maximumFractionDigits: 2 });
}

function shortName(name: string): string {
  const parts = name.split(" ").filter(Boolean);
  return parts.length > 1 ? `${parts[0][0]}. ${parts.slice(1).join(" ")}` : name;
}

function fmtDate(iso: string): string {
  return new Date(iso).toLocaleDateString("es-CL", { day: "numeric", month: "short" });
}

export default function TeamBoxplot({ widget }: { widget: TeamReportWidget }) {
  const data = widget.data as TeamBoxplotPayload;
  const wrapRef = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  const [hover, setHover] = useState<number | null>(null);

  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver((entries) => setWidth(Math.floor(entries[0].contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const players = useMemo(() => data.players ?? [], [data.players]);
  const unit = data.field?.unit ? ` ${data.field.unit}` : "";
  const height = widget.chart_height ?? 320;

  const geom = useMemo(() => {
    if (players.length === 0) return null;
    let lo = Infinity;
    let hi = -Infinity;
    for (const p of players) {
      for (const v of [p.min, p.max, p.last.value]) {
        if (v < lo) lo = v;
        if (v > hi) hi = v;
      }
    }
    const ticks = niceTicks(lo, hi);
    const yMin = Math.min(ticks[0], lo);
    const yMax = Math.max(ticks[ticks.length - 1], hi);
    const plotW = Math.max(width - PAD.left - PAD.right, players.length * MIN_BAND);
    const band = plotW / players.length;
    const plotH = height - PAD.top - PAD.bottom;
    const y = (v: number) => PAD.top + plotH - ((v - yMin) / (yMax - yMin || 1)) * plotH;
    return { ticks, band, plotW, plotH, y, svgW: plotW + PAD.left + PAD.right };
  }, [players, width, height]);

  const header = (
    <div className={styles.header}>
      <div>
        <h4 className={styles.title}>{widget.title}</h4>
        {widget.description && <p className={styles.description}>{widget.description}</p>}
      </div>
      {data.field && <span className={styles.fieldTag}>{data.field.label}{unit}</span>}
    </div>
  );

  if (data.empty || !geom) {
    return (
      <div className={styles.widget}>
        {header}
        <div className={styles.empty}>
          {data.error ? `Configuración inválida: ${data.error}` : "Ningún jugador tiene datos en este período."}
        </div>
      </div>
    );
  }

  const { ticks, band, plotH, y, svgW } = geom;
  const boxW = Math.min(26, band * 0.55);
  const hovered: TeamBoxplotPlayer | null = hover !== null ? players[hover] : null;

  return (
    <div className={styles.widget}>
      {header}

      <div className={styles.legend} aria-hidden="true">
        <span className={styles.legendItem}>
          <svg width="18" height="12"><rect x="2" y="1" width="14" height="10" fill={BOX_FILL} stroke={BOX_STROKE} rx="2" /><line x1="2" x2="16" y1="6" y2="6" stroke={MEDIAN} strokeWidth="2" /></svg>
          Caja: 50% central · línea: mediana
        </span>
        <span className={styles.legendItem}>
          <svg width="14" height="12"><line x1="7" x2="7" y1="0" y2="12" stroke={BOX_STROKE} strokeWidth="2" /></svg>
          Bigotes: rango habitual
        </span>
        <span className={styles.legendItem}>
          <svg width="10" height="10"><circle cx="5" cy="5" r="3" fill="#fff" stroke={BOX_STROKE} strokeWidth="1.5" /></svg>
          Atípico
        </span>
        <span className={styles.legendItem}>
          <svg width="14" height="14"><circle cx="7" cy="7" r="5" fill={LAST} stroke="#fff" strokeWidth="2" /></svg>
          Última toma
        </span>
      </div>

      <div ref={wrapRef} className={styles.scroll}>
        <svg
          width={svgW}
          height={height}
          role="img"
          aria-label={`${widget.title}: una caja por jugador con sus valores del período y su última toma`}
          onMouseLeave={() => setHover(null)}
        >
          {ticks.map((t) => (
            <g key={t}>
              <line x1={PAD.left} x2={svgW - PAD.right} y1={y(t)} y2={y(t)} stroke="#eef0f3" />
              <text x={PAD.left - 8} y={y(t)} textAnchor="end" dominantBaseline="middle" className={styles.tick}>
                {fmt(t)}
              </text>
            </g>
          ))}
          {data.field?.unit && (
            <text x={12} y={PAD.top + plotH / 2} transform={`rotate(-90 12 ${PAD.top + plotH / 2})`}
              textAnchor="middle" className={styles.axisLabel}>
              {data.field.label} ({data.field.unit})
            </text>
          )}

          {players.map((p, i) => {
            const cx = PAD.left + band * i + band / 2;
            const on = hover === i;
            return (
              <g key={p.player_id} onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)}
                onBlur={() => setHover(null)} tabIndex={0} className={styles.col}
                aria-label={`${p.name}: última ${fmt(p.last.value)}${unit}, mediana ${fmt(p.median)}${unit}`}>
                {/* Zona de hover: toda la columna, más grande que la marca. */}
                <rect x={cx - band / 2} y={PAD.top} width={band} height={plotH}
                  fill={on ? "#f5f7fb" : "transparent"} />
                <line x1={cx} x2={cx} y1={y(p.whisker_high)} y2={y(p.q3)} stroke={BOX_STROKE} strokeWidth={2} />
                <line x1={cx} x2={cx} y1={y(p.q1)} y2={y(p.whisker_low)} stroke={BOX_STROKE} strokeWidth={2} />
                <line x1={cx - boxW / 4} x2={cx + boxW / 4} y1={y(p.whisker_high)} y2={y(p.whisker_high)} stroke={BOX_STROKE} strokeWidth={2} />
                <line x1={cx - boxW / 4} x2={cx + boxW / 4} y1={y(p.whisker_low)} y2={y(p.whisker_low)} stroke={BOX_STROKE} strokeWidth={2} />
                <rect x={cx - boxW / 2} y={y(p.q3)} width={boxW} height={Math.max(2, y(p.q1) - y(p.q3))}
                  fill={BOX_FILL} stroke={BOX_STROKE} strokeWidth={1.5} rx={3} />
                <line x1={cx - boxW / 2} x2={cx + boxW / 2} y1={y(p.median)} y2={y(p.median)} stroke={MEDIAN} strokeWidth={2.5} />
                {p.outliers.map((v, k) => (
                  <circle key={k} cx={cx} cy={y(v)} r={3} fill="#fff" stroke={BOX_STROKE} strokeWidth={1.5} />
                ))}
                <circle cx={cx} cy={y(p.last.value)} r={on ? 6.5 : 5.5} fill={LAST} stroke="#fff" strokeWidth={2} />
                <text
                  x={cx} y={PAD.top + plotH + 10}
                  textAnchor="end"
                  transform={`rotate(-40 ${cx} ${PAD.top + plotH + 10})`}
                  className={on ? styles.nameOn : styles.name}
                >
                  {shortName(p.name)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      <div className={styles.detail} aria-live="polite">
        {hovered ? (
          <>
            <strong>{hovered.name}</strong>
            <span>Última: <b>{fmt(hovered.last.value)}{unit}</b> ({fmtDate(hovered.last.recorded_at)})</span>
            <span>Mediana {fmt(hovered.median)}{unit}</span>
            <span>Caja {fmt(hovered.q1)}–{fmt(hovered.q3)}</span>
            <span>Habitual {fmt(hovered.whisker_low)}–{fmt(hovered.whisker_high)}</span>
            <span>{hovered.n} {hovered.n === 1 ? "toma" : "tomas"}{hovered.outliers.length ? ` · ${hovered.outliers.length} atípica(s)` : ""}</span>
          </>
        ) : (
          <span className={styles.hint}>
            Pasa el cursor (o toca) un jugador para ver su detalle.
            {data.without_data > 0 && ` ${data.without_data} jugador(es) sin datos en el período.`}
          </span>
        )}
      </div>
    </div>
  );
}

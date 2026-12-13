"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { CalendarRange, ChevronLeft, ChevronRight, ClipboardList, Plus } from "lucide-react";

import Modal from "@/components/ui/Modal/Modal";
import PlayerFlags from "@/components/kine/PlayerFlags";
import { ApiError } from "@/lib/api";
import {
  type PlayerWeek, LOAD_COLORS, addDaysIso, ddmm, fetchPlayerWeek,
} from "@/lib/kinePlan";
import styles from "./PlayerWeekModal.module.css";

/** Planificación kinésica › clic en el nombre de un jugador: su semana día a
 *  día (lo planificado en su microciclo frente a lo hecho), el cumplimiento
 *  por día y la tendencia de las últimas 8 semanas. Se mueve de semana en
 *  semana; la semana visible vive en la URL (`jsem`). */

const DOW = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];
const ICON: Record<string, string> = { planned: "○", done: "●", partial: "◐", not_done: "✕" };
const STATUS_LABEL: Record<string, string> = { planned: "Planificada", done: "Realizada", partial: "Parcial", not_done: "No realizada" };
// Colores de ESTADO (reservados): realizada · parcial · no realizada · sin registro · por venir.
const ST = { done: "#16a34a", partial: "#f59e0b", not_done: "#dc2626", pending: "#9ca3af", future: "#e5e7eb" };

function pct(v: number | null | undefined): string {
  return v == null ? "—" : `${Math.round(v * 100)} %`;
}

function fmtRange(a: string, b: string): string {
  const f = (s: string) => {
    const [y, m, d] = s.split("-").map(Number);
    return new Date(y, m - 1, d).toLocaleDateString("es-CL", { day: "numeric", month: "short" });
  };
  return `${f(a)} – ${f(b)}`;
}

/** Barras apiladas por día: cuántas tareas quedaron realizadas, parciales,
 *  no realizadas, sin registro (vencidas) y por venir. */
function DayBars({ data }: { data: PlayerWeek }) {
  const rows = data.days.map((d) => {
    const c = d.compliance;
    const total = d.tasks.length;
    const done = c?.done ?? 0, partial = c?.partial ?? 0, not = c?.not_done ?? 0, pending = c?.pending ?? 0;
    const future = total - done - partial - not - pending;
    return { d, total, segs: [["done", done], ["partial", partial], ["not_done", not], ["pending", pending], ["future", future]] as [keyof typeof ST, number][] };
  });
  const max = Math.max(1, ...rows.map((r) => r.total));
  return (
    <figure className={styles.chart}>
      <figcaption className={styles.chartTitle}>Tareas por día</figcaption>
      <div className={styles.bars} role="img"
        aria-label={rows.map((r) => `${DOW[data.days.indexOf(r.d)]}: ${r.total} tareas, ${r.segs.filter(([, n]) => n).map(([k, n]) => `${n} ${k === "future" ? "por venir" : k === "pending" ? "sin registro" : STATUS_LABEL[k].toLowerCase()}`).join(", ") || "sin tareas"}`).join("; ")}>
        {rows.map((r, i) => (
          <div key={r.d.date} className={styles.barCol}
            title={`${DOW[i]} ${ddmm(r.d.date)} · ${r.total} tareas${r.d.compliance?.compliance != null ? ` · cumplimiento ${pct(r.d.compliance.compliance)}` : ""}`}>
            <span className={styles.barVal}>{r.total || ""}</span>
            <div className={styles.stack} style={{ height: `${(r.total / max) * 100}%` }}>
              {r.segs.filter(([, n]) => n > 0).map(([k, n]) => (
                <span key={k} style={{ flexGrow: n, background: ST[k] }} />
              ))}
            </div>
          </div>
        ))}
      </div>
      <div className={styles.barLabels} aria-hidden="true">
        {data.days.map((d, i) => <span key={d.date}>{DOW[i]}</span>)}
      </div>
      <div className={styles.legend}>
        <span><i style={{ background: ST.done }} />● Realizada</span>
        <span><i style={{ background: ST.partial }} />◐ Parcial</span>
        <span><i style={{ background: ST.not_done }} />✕ No realizada</span>
        <span><i style={{ background: ST.pending }} />Sin registro</span>
        <span><i style={{ background: ST.future, border: "1px solid #d1d5db" }} />Por venir</span>
      </div>
    </figure>
  );
}

/** Cumplimiento de las últimas 8 semanas (la actual a la derecha). */
function TrendBars({ data, onPick }: { data: PlayerWeek; onPick: (start: string) => void }) {
  return (
    <figure className={styles.chart}>
      <figcaption className={styles.chartTitle}>Cumplimiento · últimas 8 semanas <span className={styles.hint}>(clic en una barra para ir a esa semana; «—» = tareas sin registro)</span></figcaption>
      <div className={styles.bars} role="img"
        aria-label={data.trend.map((w) => `semana del ${ddmm(w.start)}: ${w.total ? pct(w.compliance) : "sin tareas"}`).join("; ")}>
        {data.trend.map((w) => {
          const cur = w.start === data.start;
          return (
            <button key={w.start} type="button" className={styles.barCol} onClick={() => onPick(w.start)}
              aria-label={`Ir a la semana del ${ddmm(w.start)}`}
              title={`Semana del ${ddmm(w.start)} · ${w.total} tareas · cumplimiento ${pct(w.compliance)} · registro ${pct(w.record_rate)}`}>
              <span className={styles.barVal}>{w.compliance != null ? Math.round(w.compliance * 100) : w.total ? "—" : ""}</span>
              {w.compliance != null && (
                <span className={styles.bar}
                  style={{ height: `${w.compliance * 100}%`, background: cur ? "#3538cd" : "#a5b4fc" }} />
              )}
            </button>
          );
        })}
      </div>
      <div className={styles.barLabels} aria-hidden="true">
        {data.trend.map((w) => <span key={w.start}>{ddmm(w.start)}</span>)}
      </div>
    </figure>
  );
}

export default function PlayerWeekModal({ playerId, start, onWeek, onClose }: {
  playerId: string;
  start: string;
  onWeek: (start: string) => void;
  onClose: () => void;
}) {
  const [data, setData] = useState<PlayerWeek | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchPlayerWeek(playerId, start)
      .then((d) => { if (!cancelled) { setData(d); setError(null); } })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar."); });
    return () => { cancelled = true; };
  }, [playerId, start]);

  const title = data ? data.player.name : "Jugador";
  const ws = data?.start ?? start;

  return (
    <Modal open title={title} onClose={onClose} fullScreenOnMobile>
      <div className={styles.body}>
        <div className={styles.nav}>
          <button type="button" className={styles.navBtn} onClick={() => ws && onWeek(addDaysIso(ws, -7))} aria-label="Semana anterior">
            <ChevronLeft size={18} />
          </button>
          <span className={styles.navLabel} aria-live="polite">{data ? `Semana ${fmtRange(data.start, data.end)}` : "…"}</span>
          <button type="button" className={styles.navBtn} onClick={() => ws && onWeek(addDaysIso(ws, 7))} aria-label="Semana siguiente">
            <ChevronRight size={18} />
          </button>
          <button type="button" className={styles.todayBtn} onClick={() => onWeek("")}>Esta semana</button>
          <span className={styles.spacer} />
          <Link href={`/perfil/${playerId}`} className={styles.link}>Perfil →</Link>
        </div>

        {error && <div className={styles.error} role="alert">{error}</div>}
        {!data ? <p className={styles.muted}>Cargando…</p> : (
          <>
            {data.flags && <PlayerFlags flag={data.flags} playerId={playerId} detail />}
            {data.team_objective && (
              <div className={styles.objective}><p><strong>Objetivo de la semana (equipo):</strong> {data.team_objective}</p></div>
            )}

            <div className={styles.kpis}>
              <div><span>Cumplimiento</span><strong>{pct(data.total.compliance)}</strong></div>
              <div><span>Registro</span><strong>{data.total.due ? `${data.total.recorded} / ${data.total.due}` : "—"}</strong></div>
              <div><span>Tareas</span><strong>{data.total.total}</strong></div>
              <div><span>No realizadas</span><strong>{data.total.not_done}</strong></div>
            </div>

            <div className={styles.charts}>
              <DayBars data={data} />
              <TrendBars data={data} onPick={onWeek} />
            </div>

            {data.cycles.length > 0 && (
              <p className={styles.cycles}>
                <CalendarRange size={14} aria-hidden="true" />
                {data.cycles.map((c, i) => (
                  <React.Fragment key={c.id}>
                    {i > 0 && " · "}
                    <Link href={`/planificacion-kine/microciclo/${c.id}`} className={styles.link}>
                      {c.title || "Microciclo"} {ddmm(c.start_date)}–{ddmm(c.end_date)}
                    </Link>
                  </React.Fragment>
                ))}
              </p>
            )}

            <div className={styles.days}>
              {data.days.map((d, i) => (
                <section key={d.date} className={`${styles.day} ${d.is_today ? styles.today : ""}`}
                  style={{ borderTopColor: d.plan?.load_level ? LOAD_COLORS[d.plan.load_level] : "#e5e7eb" }}
                  aria-label={`${DOW[i]} ${ddmm(d.date)}`}>
                  <header className={styles.dayHead}>
                    <strong>{DOW[i]} {ddmm(d.date)}</strong>
                    {d.md && <span className={styles.md}>{d.md}</span>}
                  </header>
                  {d.match && <span className={styles.match}>{d.match}</span>}
                  {d.injury_day && <span className={styles.muted}>Día {d.injury_day.day} lesión</span>}

                  <div className={styles.block}>
                    <span className={styles.blockTitle}>Plan</span>
                    {d.plan ? (
                      <>
                        {d.plan.label && <span className={styles.planLabel}>{d.plan.label}</span>}
                        {d.plan.load_label && (
                          <span className={styles.load} style={{ color: LOAD_COLORS[d.plan.load_level], borderColor: LOAD_COLORS[d.plan.load_level] }}>
                            {d.plan.load_label}
                          </span>
                        )}
                        {d.plan.target_rpe != null && <span className={styles.rpe}>RPE {d.plan.target_rpe}</span>}
                        {d.plan.objective && <span className={styles.objective} title={d.plan.objective}>{d.plan.objective}</span>}
                      </>
                    ) : <span className={styles.none}>—</span>}
                  </div>

                  <div className={styles.block}>
                    <span className={styles.blockTitle}>Hecho</span>
                    {d.tasks.length === 0 ? <span className={styles.none}>Sin tareas</span> : d.tasks.map((t) => (
                      <span key={t.id} className={styles.task} style={{ borderLeftColor: t.area.color }}
                        title={`${t.stage_label} · ${STATUS_LABEL[t.status]}${t.progress != null ? ` (${Math.round(t.progress * 100)} %)` : ""}`}>
                        <span aria-label={STATUS_LABEL[t.status]}>{ICON[t.status]}</span> {t.stage_label}
                        {t.progress != null && <em> {Math.round(t.progress * 100)}%</em>}
                      </span>
                    ))}
                    {d.sessions.map((s) => (
                      <Link key={s.id} href={`/planificacion-kine/sesion/${s.id}`} className={styles.link}>
                        <ClipboardList size={12} aria-hidden="true" /> Hoja de sesión{s.target_rpe != null ? ` · RPE ${s.target_rpe}` : ""}
                      </Link>
                    ))}
                    {data.can_edit && d.sessions.length === 0 && (
                      <Link href={`/planificacion-kine/sesion/nueva?jugador=${playerId}&fecha=${d.date}`} className={styles.add}>
                        <Plus size={12} aria-hidden="true" /> Sesión
                      </Link>
                    )}
                  </div>

                  {d.gps && (
                    <div className={styles.block}>
                      <span className={styles.blockTitle}>GPS{d.gps.match ? " · partido" : ""}</span>
                      <span className={styles.gps}>
                        {d.gps.tot_dist != null && <span>{Math.round(d.gps.tot_dist).toLocaleString("es-CL")} m</span>}
                        {d.gps.hsr != null && <span>HSR {Math.round(d.gps.hsr)} m</span>}
                        {d.gps.max_vel != null && <span>{d.gps.max_vel.toFixed(1)} km/h</span>}
                      </span>
                    </div>
                  )}
                </section>
              ))}
            </div>

          </>
        )}
      </div>
    </Modal>
  );
}

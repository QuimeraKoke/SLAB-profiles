"use client";

import React from "react";

import { type KineTask, type KineWeekData, type TaskStatus, prescriptionLabel } from "@/lib/kinePlan";
import styles from "./WeekPrint.module.css";

/** Documentos imprimibles de la grilla Semana («Descargar PDF» =
 *  window.print()): la pauta de un día y la semana completa. Solo se ven al
 *  imprimir; en pantalla están ocultos. */

const DOW = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
const ICON: Record<TaskStatus, string> = { planned: "○", done: "●", partial: "◐", not_done: "✕" };

function parse(s: string): Date {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
}
const fmt = (s: string, o: Intl.DateTimeFormatOptions) => parse(s).toLocaleDateString("es-CL", o);

/** Orden de la sesión: Clínica (Pre-Sesión) → resto por área → Clínica (Post-Sesión). */
export function stageGroups<T extends KineTask>(tasks: T[]): [string, string, T[]][] {
  const first = new Map<string, number>();
  const groups = new Map<string, T[]>();
  tasks.forEach((t, i) => {
    const k = t.stage_label || t.area.name;
    if (!first.has(k)) first.set(k, i);
    groups.set(k, [...(groups.get(k) ?? []), t]);
  });
  const rank = (t: T) => (t.stage === "pre" ? 0 : t.stage === "post" ? 2 : 1);
  return [...groups.entries()]
    .sort(([a, la], [b, lb]) => rank(la[0]) - rank(lb[0]) || first.get(a)! - first.get(b)!)
    .map(([k, list]) => [k, list[0].area.color, list]);
}

/** La prescripción, sin el genérico «Series» cuando no hay series ni reps. */
const rx = (it: Parameters<typeof prescriptionLabel>[0]) => {
  const l = prescriptionLabel(it);
  return l === "Series" ? "" : l;
};

function Header({ week, title, sub }: { week: KineWeekData; title: string; sub: string }) {
  return (
    <header className={styles.head}>
      <div className={styles.kicker}>Planificación kinésica · {week.category.name}</div>
      <h1>{title}</h1>
      <div className={styles.sub}>{sub}</div>
      {week.objective && <p className={styles.teamObj}><strong>Objetivo de la semana:</strong> {week.objective}</p>}
    </header>
  );
}

export function DayPauta({ week, date, tasks, title = "Pauta del día" }: {
  week: KineWeekData; date: string; tasks: KineTask[]; title?: string;
}) {
  const day = week.days.find((d) => d.date === date);
  const names = new Map(week.players.map((p) => [p.id, p.name]));
  const i = week.days.findIndex((d) => d.date === date);
  return (
    <div className={styles.doc}>
      <Header week={week} title={`${title} · ${DOW[i]} ${fmt(date, { day: "numeric", month: "long" })}`}
        sub={[day?.md, day?.match].filter(Boolean).join(" · ")} />
      {stageGroups(tasks).map(([label, color, list]) => (
        <section key={label} className={styles.stage}>
          <h2 style={{ borderLeftColor: color }}>{label}</h2>
          <table className={`${styles.table} ${styles.dayTable}`}>
            <colgroup><col className={styles.cPlayer} /><col className={styles.cEx} /><col className={styles.cRx} />
              <col className={styles.cInd} /><col className={styles.cResp} /></colgroup>
            <thead>
              <tr><th>Jugador</th><th>Ejercicio</th><th>Prescripción</th><th>Indicación</th><th>Responsable</th></tr>
            </thead>
            <tbody>
              {[...list].sort((a, b) => (names.get(a.player_id) ?? "").localeCompare(names.get(b.player_id) ?? ""))
                .map((t) => {
                  const f = week.flags[t.player_id];
                  const injury = f?.injuries?.[0];
                  const plan = week.cycle_days[t.player_id]?.[date];
                  const obj = [plan ? [plan.label, plan.objective].filter(Boolean).join(": ") : "", t.objective]
                    .filter(Boolean).join(" — ") || week.cycles[t.player_id]?.central_objective;
                  const rows = t.items.length ? t.items : [null];
                  return rows.map((it, k) => (
                    <tr key={`${t.id}-${k}`} className={k === 0 ? styles.first : undefined}>
                      {k === 0 && (
                        <td rowSpan={rows.length} className={styles.player}>
                          <strong>{names.get(t.player_id) ?? "—"}</strong>
                          {injury && <div className={styles.flag}>{injury.title}{injury.stage ? ` · ${injury.stage}` : ""}</div>}
                          {!injury && f?.status_label && <div className={styles.flag}>{f.status_label}</div>}
                          {obj && <div className={styles.obj}>{obj}</div>}
                        </td>
                      )}
                      <td>{it ? `${it.block ? `${it.block} ` : ""}${it.activity_name}` : t.protocol?.name ?? "Tarea"}</td>
                      <td>{it ? rx(it) : ""}{it?.rest_sec != null ? ` · pausa ${it.rest_sec}"` : ""}</td>
                      <td>{it?.instructions ?? ""}</td>
                      {k === 0 && <td rowSpan={rows.length}>{t.responsable?.name ?? ""}</td>}
                    </tr>
                  ));
                })}
            </tbody>
          </table>
        </section>
      ))}
      <footer className={styles.foot}>{tasks.length} tareas · {new Set(tasks.map((t) => t.player_id)).size} jugadores</footer>
    </div>
  );
}

export function WeekSheet({ week, tasksBy, players }: {
  week: KineWeekData; tasksBy: Map<string, KineTask[]>; players: KineWeekData["players"];
}) {
  const end = week.days[6]?.date ?? week.start;
  return (
    <div className={styles.doc}>
      <Header week={week}
        title={`Semana del ${fmt(week.start, { day: "numeric", month: "long" })} al ${fmt(end, { day: "numeric", month: "long" })}`}
        sub="○ planificada · ● realizada · ◐ parcial · ✕ no realizada" />
      <table className={`${styles.table} ${styles.weekTable}`}>
        <thead>
          <tr>
            <th>Jugador</th>
            <th>Plan semana</th>
            {week.days.map((d, i) => (
              <th key={d.date}>{DOW[i].slice(0, 3)} {parse(d.date).getDate()}{d.md ? ` · ${d.md}` : ""}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {players.map((p) => (
            <tr key={p.id}>
              <td className={styles.player}><strong>{p.name}</strong></td>
              <td className={styles.obj}>{week.cycles[p.id]?.central_objective ?? ""}</td>
              {week.days.map((d) => (
                <td key={d.date}>
                  {week.cycle_days[p.id]?.[d.date] && (
                    <div className={styles.wplan}>
                      <strong>{week.cycle_days[p.id][d.date].label}</strong> {week.cycle_days[p.id][d.date].objective}
                    </div>
                  )}
                  {stageGroups(tasksBy.get(`${p.id}|${d.date}`) ?? []).flatMap(([, , l]) => l).map((t) => (
                    <div key={t.id} className={styles.wtask} style={{ borderLeftColor: t.area.color }}>
                      {ICON[t.status]} {t.stage_label || t.area.name}: {t.protocol?.name ?? t.items.map((x) => x.activity_name).join(", ")}
                    </div>
                  ))}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

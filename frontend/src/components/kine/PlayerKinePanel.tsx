"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Dumbbell } from "lucide-react";

import { ApiError } from "@/lib/api";
import { type KineTask, type PlayerKinePlan, fetchPlayerKine } from "@/lib/kinePlan";
import styles from "./PlayerKinePanel.module.css";

/** Perfil del jugador › su planificación kinésica (PLAN §7.4): la semana en
 *  curso día por día y el cumplimiento de las últimas 4 semanas por área.
 *  "Sin registro" no es 0 %: se muestra aparte. */

const DOW = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];
const ICON: Record<string, string> = { planned: "○", done: "●", partial: "◐", not_done: "✕" };
const STATUS_LABEL: Record<string, string> = { planned: "Planificada", done: "Realizada", partial: "Parcial", not_done: "No realizada" };

function addDays(s: string, n: number): string {
  const [y, m, d] = s.split("-").map(Number);
  const dt = new Date(y, m - 1, d + n);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
}
function dayNum(s: string): number { return Number(s.slice(8, 10)); }
function fmtWeek(s: string): string {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("es-CL", { day: "numeric", month: "short" });
}
function label(t: KineTask): string {
  return t.protocol?.name ?? t.items.map((i) => i.activity_name).join(", ");
}

export default function PlayerKinePanel({ playerId }: { playerId: string }) {
  const [data, setData] = useState<PlayerKinePlan | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchPlayerKine(playerId)
      .then((d) => { if (!cancelled) setData(d); })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar."); });
    return () => { cancelled = true; };
  }, [playerId]);

  if (error || !data) return error ? <p className={styles.muted}>{error}</p> : null;
  const days = Array.from({ length: 7 }, (_, i) => addDays(data.this_week.start, i));
  const anyHistory = data.weeks.some((w) => w.total > 0);

  return (
    <section className={styles.card} aria-labelledby="kine-plan-title">
      <header className={styles.head}>
        <h3 id="kine-plan-title" className={styles.title}><Dumbbell size={16} aria-hidden="true" /> Planificación kinésica</h3>
        <Link href={`/planificacion-kine?semana=${data.this_week.start}`} className={styles.link}>Abrir semana →</Link>
      </header>

      <div className={styles.week}>
        {days.map((d, i) => {
          const ts = data.this_week.tasks.filter((t) => t.date === d);
          return (
            <div key={d} className={styles.day}>
              <span className={styles.dayHead}>{DOW[i]} {dayNum(d)}</span>
              {ts.length === 0 ? <span className={styles.none}>—</span> : ts.map((t) => (
                <span key={t.id} className={styles.task} style={{ borderLeftColor: t.area.color }}
                  title={`${t.area.name} · ${label(t)} · ${STATUS_LABEL[t.status]}${t.progress != null ? ` (${Math.round(t.progress * 100)} %)` : ""}`}>
                  <span aria-label={STATUS_LABEL[t.status]}>{ICON[t.status]}</span> {label(t)}
                </span>
              ))}
            </div>
          );
        })}
      </div>

      {anyHistory && (
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <caption className={styles.caption}>Cumplimiento por semana y área</caption>
            <thead>
              <tr><th scope="col">Semana</th><th scope="col">Área</th><th scope="col">Tareas</th><th scope="col">Realizadas</th><th scope="col">Cumplimiento</th></tr>
            </thead>
            <tbody>
              {data.weeks.flatMap((w) => w.areas.map((a, k) => (
                <tr key={`${w.start}-${a.area.id}`}>
                  <td>{k === 0 ? `Sem. ${fmtWeek(w.start)}` : ""}</td>
                  <td><span className={styles.dot} style={{ background: a.area.color }} aria-hidden="true" /> {a.area.name}</td>
                  <td>{a.total}</td>
                  <td>
                    {a.done}{a.partial ? ` · ${a.partial} parcial${a.partial === 1 ? "" : "es"}` : ""}
                    {a.not_done ? ` · ${a.not_done} no` : ""}{a.planned ? ` · ${a.planned} sin registro` : ""}
                  </td>
                  <td>{a.compliance != null ? `${Math.round(a.compliance * 100)} %` : <span className={styles.muted}>sin registro</span>}</td>
                </tr>
              )))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

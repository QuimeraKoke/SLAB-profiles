"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";

import { ApiError } from "@/lib/api";
import {
  type ComplianceBucket,
  type KineCompliance,
  type KineTask,
  type TaskItem,
  fetchCompliance,
  prescriptionLabel,
  repsTarget,
} from "@/lib/kinePlan";
import styles from "./ComplianceView.module.css";

/** Planificación kinésica › Cumplimiento (PLAN §7.5).
 *
 *  Lo importante es QUÉ se hizo, qué no y qué se hizo distinto a lo
 *  planificado — no sólo un porcentaje. Por eso:
 *   1. Dos números: cumplimiento (de lo registrado, cuánto se hizo) y registro
 *      (de lo vencido, cuánto se registró). Sin registro ≠ 0 %.
 *   2. Por área / por profesional, en pestañas.
 *   3. Por jugador, cada tarea con lo prescrito frente a lo hecho.
 */

const pct = (v: number | null) => (v == null ? "—" : `${Math.round(v * 100)} %`);

function tone(v: number | null): string {
  if (v == null) return styles.none;
  return v >= 0.9 ? styles.good : v >= 0.7 ? styles.mid : styles.low;
}

function Bar({ value, label }: { value: number | null; label: string }) {
  return (
    <span className={styles.barCell} aria-label={`${label}: ${pct(value)}`}>
      <span className={styles.barTrack} aria-hidden="true">
        {value != null && <span className={`${styles.barFill} ${tone(value)}`} style={{ width: `${Math.round(value * 100)}%` }} />}
      </span>
      <span className={styles.barNum}>{pct(value)}</span>
    </span>
  );
}

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
function fmtDay(s: string): string {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("es-CL", { weekday: "short", day: "numeric", month: "short" });
}

/** Lo hecho de un ítem frente a lo prescrito, en palabras. */
function itemOutcome(it: TaskItem): { text: string; kind: "ok" | "diff" | "none" | "miss" } {
  if (it.kind === "tarea") {
    if (it.done == null) return { text: "sin registrar", kind: "none" };
    return it.done ? { text: "hecho", kind: "ok" } : { text: "no se hizo", kind: "miss" };
  }
  if (it.kind === "tiempo") {
    if (it.done_duration_min == null) {
      if (it.done == null) return { text: "sin registrar", kind: "none" };
      return it.done ? { text: "completo", kind: "ok" } : { text: "no se hizo", kind: "miss" };
    }
    const target = it.duration_min ?? 0;
    if (target && it.done_duration_min < target) return { text: `${it.done_duration_min} de ${target} min`, kind: "diff" };
    return { text: `${it.done_duration_min} min · completo`, kind: "ok" };
  }
  // series
  const done = it.done_reps;
  if (done == null) {
    if (it.done == null) return { text: "sin registrar", kind: "none" };
    return it.done ? { text: "completo", kind: "ok" } : { text: "no se hizo", kind: "miss" };
  }
  const sets = it.sets ?? done.length;
  const per = repsTarget(it.reps);
  const doneSets = done.filter((r) => r > 0).length;
  if (per == null) {
    return doneSets >= sets ? { text: "completo", kind: "ok" } : { text: `${doneSets} de ${sets} series`, kind: "diff" };
  }
  const want = sets * per;
  const got = done.reduce((a, b) => a + b, 0);
  if (got >= want && done.length >= sets) {
    return { text: got > want ? `${done.join("·")} (+${got - want} reps)` : "completo", kind: "ok" };
  }
  const parts = [done.join("·")];
  if (doneSets < sets) parts.push(`${doneSets} de ${sets} series`);
  parts.push(`faltaron ${want - got} reps`);
  return { text: `${parts[0]} (${parts.slice(1).join(", ")})`, kind: got === 0 ? "miss" : "diff" };
}

function taskState(t: KineTask, today: string): { icon: string; label: string; cls: string } {
  if (t.status === "done") return { icon: "●", label: "Realizada", cls: styles.okTxt };
  if (t.status === "partial") return { icon: "◐", label: "Con diferencias", cls: styles.diffTxt };
  if (t.status === "not_done") return { icon: "✕", label: `No realizada${t.reason ? ` · ${t.reason}` : ""}`, cls: styles.missTxt };
  return t.date <= today
    ? { icon: "○", label: "Sin registrar", cls: styles.noneTxt }
    : { icon: "○", label: "Planificada", cls: styles.noneTxt };
}

function PlayerTasks({ tasks, today }: { tasks: KineTask[]; today: string }) {
  return (
    <ul className={styles.tasks}>
      {tasks.map((t) => {
        const st = taskState(t, today);
        const showItems = t.status === "partial" || t.status === "done";
        return (
          <li key={t.id} className={styles.task} style={{ borderLeftColor: t.area.color }}>
            <div className={styles.taskHead}>
              <span className={styles.taskWhen}>{fmtDay(t.date)}</span>
              <span className={styles.taskWhat}>{t.area.name} · {t.protocol?.name ?? t.items.map((i) => i.activity_name).join(", ")}</span>
              <span className={`${styles.taskState} ${st.cls}`}>
                <span aria-hidden="true">{st.icon}</span> {st.label}
                {t.progress != null && t.status !== "not_done" ? ` · ${pct(t.progress)}` : ""}
              </span>
            </div>
            {showItems && (
              <ul className={styles.items}>
                {t.items.map((it, k) => {
                  const o = itemOutcome(it);
                  return (
                    <li key={k} className={styles.item}>
                      <span className={styles.itemName}>{it.activity_name}</span>
                      <span className={styles.itemPresc}>{prescriptionLabel(it)}</span>
                      <span className={`${styles.itemOut} ${styles[`o_${o.kind}`]}`}>→ {o.text}</span>
                    </li>
                  );
                })}
              </ul>
            )}
            {t.comment && <p className={styles.comment}>“{t.comment}”</p>}
          </li>
        );
      })}
    </ul>
  );
}

function GroupTable({ rows }: { rows: { key: string; name: React.ReactNode; b: ComplianceBucket }[] }) {
  return (
    <div className={styles.tableWrap}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col"> </th>
            <th scope="col">Tareas</th>
            <th scope="col">Cumplimiento</th>
            <th scope="col">Registro</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <th scope="row">{r.name}</th>
              <td className={styles.num}>{r.b.total}</td>
              <td><Bar value={r.b.compliance} label="Cumplimiento" /></td>
              <td><Bar value={r.b.record_rate} label="Registro" /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function ComplianceView({ categoryId, desde, hasta, area, onRange, areas, onArea }: {
  categoryId: string; desde: string; hasta: string; area: string;
  onRange: (desde: string, hasta: string) => void;
  areas: { id: string; name: string }[];
  onArea: (id: string) => void;
}) {
  const [data, setData] = useState<KineCompliance | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [now] = useState(() => Date.now());
  const [groupBy, setGroupBy] = useState<"area" | "prof">("area");
  const [onlyIssues, setOnlyIssues] = useState(false);
  const today = iso(new Date(now));

  useEffect(() => {
    let cancelled = false;
    fetchCompliance(categoryId, { desde, hasta, area })
      .then((d) => { if (!cancelled) { setData(d); setError(null); } })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar."); });
    return () => { cancelled = true; };
  }, [categoryId, desde, hasta, area]);

  const preset = (days: number) => onRange(iso(new Date(now - (days - 1) * 86400000)), today);
  const players = (data?.players ?? []).filter((p) => !onlyIssues || p.partial || p.not_done || p.pending);

  return (
    <div className={styles.wrap}>
      <div className={styles.filters}>
        <label className={styles.field}><span>Desde</span>
          <input type="date" value={data?.desde ?? desde} onChange={(e) => onRange(e.target.value, data?.hasta ?? hasta)} /></label>
        <label className={styles.field}><span>Hasta</span>
          <input type="date" value={data?.hasta ?? hasta} onChange={(e) => onRange(data?.desde ?? desde, e.target.value)} /></label>
        <label className={styles.field}><span>Área</span>
          <select value={area} onChange={(e) => onArea(e.target.value)}>
            <option value="">Todas</option>
            {areas.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select></label>
        <div className={styles.presets}>
          {[7, 28, 90].map((d) => <button key={d} type="button" onClick={() => preset(d)}>{d} días</button>)}
        </div>
      </div>

      {error && <div className={styles.error} role="alert">{error}</div>}
      {!data ? <p className={styles.muted}>Cargando…</p> : data.total.total === 0 ? (
        <p className={styles.muted}>No hay tareas planificadas en este período.</p>
      ) : (
        <>
          {/* 1 · Los dos números */}
          <div className={styles.tiles}>
            <div className={styles.tile}>
              <span className={`${styles.tileValue} ${tone(data.total.compliance)}`}>{pct(data.total.compliance)}</span>
              <span className={styles.tileLabel}><strong>Cumplimiento</strong> · de lo registrado, cuánto se hizo</span>
              <span className={styles.tileSub}>
                {data.total.done} realizadas · {data.total.partial} con diferencias · {data.total.not_done} no realizadas
              </span>
            </div>
            <div className={styles.tile}>
              <span className={`${styles.tileValue} ${tone(data.total.record_rate)}`}>{pct(data.total.record_rate)}</span>
              <span className={styles.tileLabel}><strong>Registro</strong> · de las tareas ya vencidas, cuántas se registraron</span>
              <span className={styles.tileSub}>
                {data.total.pending ? `${data.total.pending} vencidas sin registrar` : "Todo lo vencido tiene registro"}
              </span>
            </div>
          </div>

          {/* 2 · Por área / por profesional */}
          <section className={styles.card}>
            <div className={styles.tabs} role="tablist" aria-label="Agrupar por">
              <button type="button" role="tab" aria-selected={groupBy === "area"}
                className={groupBy === "area" ? styles.tabOn : styles.tab} onClick={() => setGroupBy("area")}>Por área</button>
              <button type="button" role="tab" aria-selected={groupBy === "prof"}
                className={groupBy === "prof" ? styles.tabOn : styles.tab} onClick={() => setGroupBy("prof")}>Por profesional</button>
            </div>
            {groupBy === "area" ? (
              <GroupTable rows={data.areas.map((a) => ({ key: a.area.id, b: a, name: (
                <><span className={styles.dot} style={{ background: a.area.color }} aria-hidden="true" /> {a.area.name}</>
              ) }))} />
            ) : (
              <GroupTable rows={data.responsables.map((r) => ({ key: r.name, name: r.name, b: r }))} />
            )}
          </section>

          {/* 3 · Por jugador, con el detalle */}
          <section className={styles.card}>
            <div className={styles.playersHead}>
              <h3 className={styles.cardTitle}>Por jugador <span className={styles.hint}>· peor cumplimiento primero</span></h3>
              <label className={styles.check}>
                <input type="checkbox" checked={onlyIssues} onChange={(e) => setOnlyIssues(e.target.checked)} />
                Solo con diferencias, no realizadas o sin registrar
              </label>
            </div>
            {players.length === 0 ? <p className={styles.muted}>Todos cumplieron lo planificado.</p> : (
              <div className={styles.players}>
                {players.map((p) => (
                  <details key={p.player_id} className={styles.player} open={players.length <= 3}>
                    <summary className={styles.playerSum}>
                      <span className={styles.playerName}>{p.name}</span>
                      <span className={styles.playerCounts}>
                        <span className={styles.okTxt}>{p.done} ●</span>
                        {p.partial > 0 && <span className={styles.diffTxt}>{p.partial} ◐ con diferencias</span>}
                        {p.not_done > 0 && <span className={styles.missTxt}>{p.not_done} ✕ no realizadas</span>}
                        {p.pending > 0 && <span className={styles.noneTxt}>{p.pending} sin registrar</span>}
                      </span>
                      <Bar value={p.compliance} label="Cumplimiento" />
                    </summary>
                    <PlayerTasks tasks={p.tasks} today={today} />
                    <Link href={`/perfil/${p.player_id}`} className={styles.link}>Ver perfil →</Link>
                  </details>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}

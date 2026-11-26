"use client";

import React, { useState } from "react";
import { Check, RotateCcw, X } from "lucide-react";

import { ApiError } from "@/lib/api";
import { type ItemRecord, type KineTask, prescriptionLabel, recordTask, repsTarget } from "@/lib/kinePlan";
import styles from "./RecordCard.module.css";

/** Registrar lo realizado de UNA tarea (PLAN §7.3) — pensado para el celular:
 *  "Todo completo" con un toque para el caso normal; si no, las reps de cada
 *  serie (vacío = no registrada), los minutos o el hecho/no hecho; o "No
 *  realizada" con motivo. El estado (realizada/parcial) lo calcula el servidor. */

const STATUS_LABEL: Record<string, string> = {
  planned: "Planificada", done: "Realizada", partial: "Parcial", not_done: "No realizada",
};

type Draft = Record<string, { reps: string[]; minutes: string; done: boolean | null; comment: string }>;

function draftFrom(task: KineTask): Draft {
  return Object.fromEntries(task.items.map((it) => [it.id ?? "", {
    reps: Array.from({ length: Math.max(it.sets ?? 0, it.done_reps?.length ?? 0) },
      (_, i) => (it.done_reps?.[i] ?? "") === "" ? "" : String(it.done_reps?.[i])),
    minutes: it.done_duration_min != null ? String(it.done_duration_min) : "",
    done: it.done,
    comment: it.done_comment ?? "",
  }]));
}

export default function RecordCard({ task, reasons, onChange, playerName, flags }: {
  task: KineTask; reasons: string[]; onChange: (t: KineTask, msg: string) => void; playerName?: string;
  /** Alertas / estado médico del jugador (PlayerFlags), bajo el encabezado. */
  flags?: React.ReactNode;
}) {
  const [draft, setDraft] = useState<Draft>(() => draftFrom(task));
  const [dirty, setDirty] = useState(false);
  const [askReason, setAskReason] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const set = (id: string, patch: Partial<Draft[string]>) => {
    setDraft((d) => ({ ...d, [id]: { ...d[id], ...patch } }));
    setDirty(true);
  };

  const run = async (body: Parameters<typeof recordTask>[1], msg: string) => {
    setBusy(true);
    setError(null);
    try {
      const t = await recordTask(task.id, body);
      setDraft(draftFrom(t));
      setDirty(false);
      setAskReason(false);
      onChange(t, msg);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No se pudo guardar.");
    } finally {
      setBusy(false);
    }
  };

  const save = () => {
    const items: ItemRecord[] = task.items.map((it) => {
      const d = draft[it.id ?? ""];
      const filled = d.reps.some((r) => r !== "");
      return {
        id: it.id ?? "",
        // Series a medio llenar: las vacías cuentan como 0 (se hizo menos).
        done_reps: it.kind === "series" && filled ? d.reps.map((r) => (r === "" ? 0 : Number(r))) : null,
        done: it.kind === "tarea" ? d.done : null,
        done_load: null,
        done_duration_min: it.kind === "tiempo" && d.minutes !== "" ? Number(d.minutes) : null,
        done_comment: d.comment,
      };
    });
    void run({ action: "record", items }, "Registro guardado.");
  };

  const pct = task.progress != null ? Math.round(task.progress * 100) : null;

  return (
    <article className={`${styles.card} ${styles[`st_${task.status}`] ?? ""}`} style={{ borderLeftColor: task.area.color }}>
      <header className={styles.head}>
        <div>
          {playerName && <strong className={styles.player}>{playerName}</strong>}
          <span className={styles.area}>{task.area.name}{task.protocol ? ` · ${task.protocol.name}` : ""}</span>
          {task.objective && <span className={styles.objective}>{task.objective}</span>}
        </div>
        <span className={styles.status}>
          {STATUS_LABEL[task.status]}{pct != null ? ` · ${pct} %` : ""}
          {task.status === "not_done" && task.reason ? ` · ${task.reason}` : ""}
        </span>
      </header>

      {flags}
      {error && <p className={styles.error} role="alert">{error}</p>}

      <ol className={styles.items}>
        {task.items.map((it) => {
          const id = it.id ?? "";
          const d = draft[id];
          const target = repsTarget(it.reps);
          return (
            <li key={id} className={styles.item}>
              <div className={styles.itemHead}>
                <span className={styles.itemName}>
                  {it.activity_name}
                  {task.status !== "planned" && task.status !== "not_done"
                    && it.done_reps == null && it.done == null && it.done_duration_min == null
                    && <span className={styles.unrecorded}>sin registrar</span>}
                </span>
                <span className={styles.presc}>{prescriptionLabel(it)}</span>
              </div>
              {it.kind === "series" && (
                <div className={styles.sets} role="group" aria-label={`Repeticiones hechas de ${it.activity_name}`}>
                  {d.reps.map((r, i) => (
                    <label key={i} className={styles.set}>
                      <span>S{i + 1}</span>
                      <input type="number" inputMode="numeric" min={0} value={r}
                        placeholder={target != null ? String(target) : "✓"}
                        aria-label={`Serie ${i + 1} de ${it.activity_name}`}
                        onChange={(e) => set(id, { reps: d.reps.map((x, k) => (k === i ? e.target.value : x)) })} />
                    </label>
                  ))}
                  {d.reps.length === 0 && <span className={styles.muted}>Sin series definidas</span>}
                </div>
              )}
              {it.kind === "tiempo" && (
                <label className={styles.set}>
                  <span>min</span>
                  <input type="number" inputMode="decimal" min={0} step="any" value={d.minutes}
                    placeholder={it.duration_min != null ? String(it.duration_min) : ""}
                    aria-label={`Minutos de ${it.activity_name}`} onChange={(e) => set(id, { minutes: e.target.value })} />
                </label>
              )}
              {it.kind === "tarea" && (
                <label className={styles.check}>
                  <input type="checkbox" checked={d.done === true} onChange={(e) => set(id, { done: e.target.checked })} />
                  Hecho
                </label>
              )}
            </li>
          );
        })}
      </ol>

      {askReason ? (
        <div className={styles.reasonRow}>
          <label className={styles.reasonField}>
            <span>Motivo</span>
            <select value={reason} onChange={(e) => setReason(e.target.value)}>
              <option value="">— Elegir —</option>
              {reasons.map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
          </label>
          <button type="button" className={styles.danger} disabled={!reason || busy}
            onClick={() => run({ action: "not_done", reason }, "Marcada como no realizada.")}>Confirmar</button>
          <button type="button" className={styles.ghost} onClick={() => setAskReason(false)}>Cancelar</button>
        </div>
      ) : (
        <div className={styles.actions}>
          <button type="button" className={styles.primary} disabled={busy}
            onClick={() => run({ action: "complete" }, "Tarea completa.")}>
            <Check size={16} aria-hidden="true" /> Todo completo
          </button>
          <button type="button" className={styles.secondary} disabled={busy || !dirty} onClick={save}>Guardar</button>
          <button type="button" className={styles.ghost} disabled={busy} onClick={() => setAskReason(true)}>
            <X size={15} aria-hidden="true" /> No realizada
          </button>
          {task.status !== "planned" && (
            <button type="button" className={styles.ghost} disabled={busy}
              onClick={() => run({ action: "reset" }, "Registro deshecho.")}>
              <RotateCcw size={14} aria-hidden="true" /> Deshacer
            </button>
          )}
        </div>
      )}
    </article>
  );
}

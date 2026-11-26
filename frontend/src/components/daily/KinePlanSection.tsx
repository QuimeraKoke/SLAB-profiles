"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Plus } from "lucide-react";

import { ApiError } from "@/lib/api";
import { useConfirm } from "@/components/ui/ConfirmDialog/ConfirmDialog";
import { useToast } from "@/components/ui/Toast/Toast";
import PlayerFlags from "@/components/kine/PlayerFlags";
import TaskModal from "@/components/kine/TaskModal";
import {
  type DailyKinePlan,
  type KineActivity,
  type KineMeta,
  type KineProtocol,
  type KineTask,
  fetchActivities,
  fetchDailyKine,
  fetchKineMeta,
  fetchProtocols,
} from "@/lib/kinePlan";
import styles from "./KinePlanSection.module.css";

/** Daily › 2 · Plan kinésico, desde la Planificación kinésica
 *  (PLAN_PLANIFICACION_KINE.md §8): AYER planificado/hecho — "¿se hizo?" — y
 *  HOY editable (agregar, editar, eliminar). Reemplaza la tabla de texto libre
 *  (core.KineDailyEntry), que quedó en desuso. */

const STATUS: Record<string, { icon: string; label: string }> = {
  planned: { icon: "○", label: "Planificada" },
  done: { icon: "●", label: "Realizada" },
  partial: { icon: "◐", label: "Parcial" },
  not_done: { icon: "✕", label: "No realizada" },
};

function fmt(d: string): string {
  const [y, m, day] = d.split("-").map(Number);
  return new Date(y, m - 1, day).toLocaleDateString("es-CL", { weekday: "short", day: "numeric", month: "short" });
}

function label(t: KineTask): string {
  const first = t.protocol?.name ?? t.items[0]?.activity_name ?? "Tarea";
  const extra = t.protocol ? 0 : t.items.length - 1;
  return extra > 0 ? `${first} +${extra}` : first;
}

type Row = KineTask & { player_name: string };

function group(tasks: Row[]) {
  const m = new Map<string, { name: string; tasks: Row[] }>();
  for (const t of tasks) {
    const g = m.get(t.player_id) ?? { name: t.player_name, tasks: [] };
    g.tasks.push(t);
    m.set(t.player_id, g);
  }
  return [...m.entries()];
}

export default function KinePlanSection({ categoryId, date }: { categoryId: string; date: string }) {
  const { toast } = useToast();
  const { confirm } = useConfirm();
  const [data, setData] = useState<DailyKinePlan | null>(null);
  const [meta, setMeta] = useState<KineMeta | null>(null);
  const [activities, setActivities] = useState<KineActivity[]>([]);
  const [protocols, setProtocols] = useState<KineProtocol[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [editing, setEditing] = useState<{ task: KineTask | null; playerId: string } | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchDailyKine(categoryId, date)
      .then((d) => { if (!cancelled) { setData(d); setError(null); } })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar el plan kinésico."); });
    return () => { cancelled = true; };
  }, [categoryId, date, reload]);

  // El catálogo sólo hace falta para editar: se pide una vez, al abrir.
  const openEditor = useCallback((task: KineTask | null, playerId: string) => {
    setEditing({ task, playerId });
    if (!meta) {
      fetchKineMeta().then(setMeta).catch(() => {});
      fetchActivities({}).then((r) => setActivities(r.activities)).catch(() => {});
      fetchProtocols().then((r) => setProtocols(r.protocols)).catch(() => {});
    }
  }, [meta]);

  const editable = useMemo(() => new Set(data?.editable_area_ids ?? []), [data]);
  const canPlan = editable.size > 0;

  if (error) return <p className={styles.error} role="alert">{error}</p>;
  if (!data) return <p className={styles.muted}>Cargando plan kinésico…</p>;

  const yesterday = group(data.yesterday.tasks);
  const today = group(data.today.tasks);
  const doneY = data.yesterday.tasks.filter((t) => t.status === "done").length;

  return (
    <div className={styles.wrap}>
      <div className={styles.cols}>
        <div className={styles.col}>
          <h3 className={styles.colTitle}>
            Ayer · {fmt(data.yesterday.date)}
            {data.yesterday.tasks.length > 0 && (
              <span className={styles.colMeta}>{doneY}/{data.yesterday.tasks.length} realizadas</span>
            )}
          </h3>
          {yesterday.length === 0 ? <p className={styles.muted}>Nada planificado.</p> : (
            <ul className={styles.list}>
              {yesterday.map(([pid, g]) => (
                <li key={pid} className={styles.row}>
                  <span className={styles.player}>{g.name}</span>
                  <span className={styles.chips}>
                    {g.tasks.map((t) => (
                      <span key={t.id} className={`${styles.chip} ${styles[`st_${t.status}`] ?? ""}`} style={{ borderLeftColor: t.area.color }}
                        title={`${t.area.name} · ${STATUS[t.status].label}${t.reason ? ` · ${t.reason}` : ""}`}>
                        <span aria-label={STATUS[t.status].label}>{STATUS[t.status].icon}</span> {label(t)}
                        {t.progress != null && <span className={styles.pct}>{Math.round(t.progress * 100)} %</span>}
                      </span>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className={styles.col}>
          <h3 className={styles.colTitle}>
            Hoy · {fmt(data.today.date)}
            {canPlan && (
              <button type="button" className={styles.addBtn} onClick={() => openEditor(null, "")}>
                <Plus size={14} aria-hidden="true" /> Agregar
              </button>
            )}
          </h3>
          {today.length === 0 ? <p className={styles.muted}>Nada planificado para hoy.</p> : (
            <ul className={styles.list}>
              {today.map(([pid, g]) => (
                <li key={pid} className={styles.row}>
                  <span className={styles.player}>
                    {g.name}
                    <PlayerFlags flag={data.flags[pid]} playerId={pid} />
                  </span>
                  <span className={styles.chips}>
                    {g.tasks.map((t) => (
                      <button key={t.id} type="button" className={`${styles.chip} ${styles.chipBtn}`}
                        style={{ borderLeftColor: t.area.color }} onClick={() => openEditor(t, pid)}
                        title={`${t.area.name} · ${STATUS[t.status].label}${editable.has(t.area.id) ? "" : " · solo lectura"}`}>
                        <span aria-label={STATUS[t.status].label}>{STATUS[t.status].icon}</span> {label(t)}
                      </button>
                    ))}
                    {canPlan && (
                      <button type="button" className={styles.plus} onClick={() => openEditor(null, pid)}
                        aria-label={`Agregar tarea a ${g.name}`}><Plus size={13} /></button>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      <Link href={`/planificacion-kine?semana=${data.today.date}`} className={styles.link}>
        Abrir la planificación kinésica de la semana →
      </Link>

      {editing && meta && (
        <TaskModal
          categoryId={categoryId}
          task={editing.task}
          playerId={editing.playerId}
          date={data.today.date}
          players={data.players}
          flags={data.flags}
          meta={meta}
          activities={activities}
          protocols={protocols}
          editable={editable}
          onClose={() => setEditing(null)}
          onSaved={(msg) => { toast.success(msg); setEditing(null); setReload((n) => n + 1); }}
          confirm={confirm}
        />
      )}
    </div>
  );
}

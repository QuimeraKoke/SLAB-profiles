"use client";

import React, { useState } from "react";

import { ApiError } from "@/lib/api";
import Link from "next/link";

import Modal from "@/components/ui/Modal/Modal";
import type { useConfirm } from "@/components/ui/ConfirmDialog/ConfirmDialog";
import ItemsEditor from "@/components/kine/ItemsEditor";
import PlayerFlags from "@/components/kine/PlayerFlags";
import RecordCard from "@/components/kine/RecordCard";
import {
  type KineActivity,
  type KineMeta,
  type KineProtocol,
  type KineTask,
  type PlayerFlag,
  type ProtocolItem,
  createTasks,
  deleteTask,
  toItemBody,
  updateTask,
} from "@/lib/kinePlan";
import styles from "./TaskModal.module.css";

/** Planificar / editar / registrar UNA tarea kinésica. Lo usan la Semana
 *  (planificacion-kine) y el Daily. Sin `task`: crea; sin `playerId`: pide
 *  el jugador (el Daily agrega desde una lista). */

function fmtDay(s: string): string {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("es-CL", { day: "numeric", month: "short" });
}

export interface TaskModalProps {
  categoryId: string;
  task: KineTask | null;
  playerId: string;
  date: string;
  /** Etiqueta del día (MD-1…), opcional. */
  dayLabel?: string;
  players: { id: string; name: string }[];
  flags?: Record<string, PlayerFlag>;
  meta: KineMeta;
  activities: KineActivity[];
  protocols: KineProtocol[];
  editable: Set<string>;
  onClose: () => void;
  onSaved: (msg: string) => void;
  confirm: ReturnType<typeof useConfirm>["confirm"];
}

export default function TaskModal({
  categoryId, task, playerId: initialPlayer, date, dayLabel, players, flags, meta, activities, protocols,
  editable, onClose, onSaved, confirm,
}: TaskModalProps) {
  const [playerId, setPlayerId] = useState(task?.player_id ?? initialPlayer);
  const player = players.find((p) => p.id === playerId);
  const readOnly = task !== null && !editable.has(task.area.id);
  const areas = meta.areas.filter((a) => a.is_active && editable.has(a.id));
  const [areaId, setAreaId] = useState(task?.area.id ?? areas[0]?.id ?? "");
  const [protocolId, setProtocolId] = useState(task?.protocol?.id ?? "");
  const [objective, setObjective] = useState(task?.objective ?? "");
  const [items, setItems] = useState<ProtocolItem[]>(task?.items ?? []);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const areaProtocols = protocols.filter((p) => p.area.id === areaId);
  const pickProtocol = (id: string) => {
    setProtocolId(id);
    const p = protocols.find((x) => x.id === id);
    if (p) setItems(p.items.map((it) => ({ ...it })));
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!playerId) {
      setError("Elige el jugador.");
      document.getElementById("task-player")?.focus();
      return;
    }
    if (items.length === 0) {
      setError("Agrega al menos un ejercicio o elige un protocolo.");
      document.getElementById("task-pick")?.focus();
      return;
    }
    setSaving(true);
    setError(null);
    try {
      if (task) {
        await updateTask(task.id, { objective, items: items.map(toItemBody) });
        onSaved("Tarea actualizada.");
      } else {
        await createTasks({
          category_id: categoryId, player_ids: [playerId], dates: [date], area_id: areaId, objective,
          protocol_id: protocolId || null, items: items.map(toItemBody),
        });
        onSaved("Tarea planificada.");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo guardar.");
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!task) return;
    const ok = await confirm({
      title: "Eliminar tarea", variant: "danger", confirmLabel: "Eliminar",
      message: `Se elimina la tarea de ${player?.name ?? "este jugador"} del ${fmtDay(date)}${task.status !== "planned" ? ", incluido lo registrado como realizado" : ""}.`,
    });
    if (!ok) return;
    try {
      await deleteTask(task.id);
      onSaved("Tarea eliminada.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo eliminar.");
    }
  };

  const title = `${player?.name ?? "Nueva tarea"} · ${fmtDay(date)}${dayLabel ? ` (${dayLabel})` : ""}`;

  if (readOnly && task) {
    return (
      <Modal open title={title} onClose={onClose} fullScreenOnMobile>
        <div className={styles.form}>
          <p><span className={styles.dot} style={{ background: task.area.color }} /> {task.stage_label || task.area.name}{task.protocol ? ` · ${task.protocol.name}` : ""}</p>
          {task.session_id && <Link href={`/planificacion-kine/sesion/${task.session_id}`}>Ver hoja de sesión →</Link>}
          {task.objective && <p className={styles.muted}>{task.objective}</p>}
          <ol>{task.items.map((it, i) => <li key={i}>{it.activity_name}</li>)}</ol>
          <p className={styles.muted}>Solo lectura: esta área la planifica otro responsable.</p>
        </div>
      </Modal>
    );
  }

  return (
    <Modal open title={title} onClose={onClose} fullScreenOnMobile>
      <form className={styles.form} onSubmit={submit} noValidate>
        {!task && !initialPlayer && (
          <label className={styles.field}><span>Jugador</span>
            <select id="task-player" value={playerId} onChange={(e) => setPlayerId(e.target.value)}>
              <option value="">— Elegir jugador —</option>
              {players.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select></label>
        )}
        {playerId && <PlayerFlags flag={flags?.[playerId]} playerId={playerId} detail />}
        {task?.session_id && (
          <p className={styles.muted}>
            {task.stage_label} · parte de una sesión.{" "}
            <Link href={`/planificacion-kine/sesion/${task.session_id}`}>Ver hoja de sesión →</Link>
          </p>
        )}
        {error && <div className={styles.error} role="alert">{error}</div>}
        <div className={styles.formGrid}>
          <label className={styles.field}><span>Área</span>
            <select value={areaId} disabled={task !== null} onChange={(e) => { setAreaId(e.target.value); setProtocolId(""); }}>
              {(task ? meta.areas.filter((a) => a.id === task.area.id) : areas).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select></label>
          {!task && (
            <label className={styles.field}><span>Desde protocolo</span>
              <select value={protocolId} onChange={(e) => pickProtocol(e.target.value)}>
                <option value="">— Ejercicios sueltos —</option>
                {areaProtocols.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select></label>
          )}
        </div>
        <label className={styles.field}><span>Objetivo</span>
          <input value={objective} placeholder="Ej.: prevención · descarga post-partido" onChange={(e) => setObjective(e.target.value)} /></label>
        <ItemsEditor items={items} onChange={setItems} activities={activities} areaId={areaId}
          loadUnits={meta.load_units} categories={meta.categories} pickId="task-pick" />
        {task && (
          <details className={styles.recordBox} open={task.status !== "planned"}>
            <summary>Registrar lo realizado</summary>
            <RecordCard task={task} reasons={meta.reasons}
              onChange={(_t, msg) => onSaved(msg)} />
          </details>
        )}
        <div className={styles.actions}>
          {task && <button type="button" className={styles.dangerBtn} onClick={remove}>Eliminar</button>}
          <span className={styles.spacer} />
          <button type="button" className={styles.secondaryBtn} onClick={onClose}>Cancelar</button>
          <button type="submit" className={styles.primaryBtn} disabled={saving}>{saving ? "Guardando…" : "Guardar"}</button>
        </div>
      </form>
    </Modal>
  );
}


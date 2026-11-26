"use client";

import React, { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";

import { type KineActivity, type ProtocolItem, defaultsFrom } from "@/lib/kinePlan";
import styles from "./ItemsEditor.module.css";

/** Lista ordenada de ejercicios con su prescripción — la misma en un
 *  protocolo y en una tarea: elegir del maestro, ajustar series/reps/carga o
 *  duración, reordenar y quitar. */

const num = (v: string) => (v === "" ? null : Number(v));

export default function ItemsEditor({
  items, onChange, activities, areaId, loadUnits, pickId = "items-pick",
}: {
  items: ProtocolItem[];
  onChange: (items: ProtocolItem[]) => void;
  activities: KineActivity[];
  /** Los ejercicios de esta área aparecen primero en el selector. */
  areaId: string;
  loadUnits: string[];
  pickId?: string;
}) {
  const [pick, setPick] = useState("");
  const options = useMemo(() => {
    const inArea = (a: KineActivity) => a.areas.some((x) => x.id === areaId);
    return [...activities].sort((a, b) => Number(inArea(b)) - Number(inArea(a)) || a.name.localeCompare(b.name));
  }, [activities, areaId]);

  const patch = (i: number, p: Partial<ProtocolItem>) => onChange(items.map((x, k) => (k === i ? { ...x, ...p } : x)));
  const move = (i: number, d: -1 | 1) => {
    const j = i + d;
    if (j < 0 || j >= items.length) return;
    const n = [...items];
    [n[i], n[j]] = [n[j], n[i]];
    onChange(n);
  };
  const add = () => {
    const a = activities.find((x) => x.id === pick);
    if (!a) return;
    onChange([...items, { ...defaultsFrom(a), activity_id: a.id, activity_name: a.name, kind: a.kind }]);
    setPick("");
  };

  return (
    <div className={styles.box}>
      {items.length === 0 && <p className={styles.muted}>Agrega ejercicios del maestro con el selector de abajo.</p>}
      {items.map((it, i) => (
        <div key={`${it.activity_id}-${i}`} className={styles.row}>
          <div className={styles.head}>
            <strong>{i + 1}. {it.activity_name}</strong>
            <span className={styles.btns}>
              <button type="button" onClick={() => move(i, -1)} disabled={i === 0} aria-label={`Subir ${it.activity_name}`}><ArrowUp size={14} /></button>
              <button type="button" onClick={() => move(i, 1)} disabled={i === items.length - 1} aria-label={`Bajar ${it.activity_name}`}><ArrowDown size={14} /></button>
              <button type="button" onClick={() => onChange(items.filter((_, k) => k !== i))} aria-label={`Quitar ${it.activity_name}`}><Trash2 size={14} /></button>
            </span>
          </div>
          {it.kind === "series" && (
            <div className={styles.grid}>
              <label className={styles.field}><span>Series</span>
                <input type="number" min={0} inputMode="numeric" value={it.sets ?? ""} onChange={(e) => patch(i, { sets: num(e.target.value) })} /></label>
              <label className={styles.field}><span>Reps</span>
                <input value={it.reps} onChange={(e) => patch(i, { reps: e.target.value })} /></label>
              <label className={styles.field}><span>Carga</span>
                <input type="number" min={0} step="any" inputMode="decimal" value={it.load ?? ""} onChange={(e) => patch(i, { load: num(e.target.value) })} /></label>
              <label className={styles.field}><span>Unidad</span>
                <select value={it.load_unit} onChange={(e) => patch(i, { load_unit: e.target.value })}>
                  <option value="">—</option>
                  {loadUnits.map((u) => <option key={u} value={u}>{u}</option>)}
                </select></label>
              <label className={styles.field}><span>Descanso (s)</span>
                <input type="number" min={0} inputMode="numeric" value={it.rest_sec ?? ""} onChange={(e) => patch(i, { rest_sec: num(e.target.value) })} /></label>
            </div>
          )}
          {it.kind === "tiempo" && (
            <div className={styles.grid}>
              <label className={styles.field}><span>Duración (min)</span>
                <input type="number" min={0} step="any" inputMode="decimal" value={it.duration_min ?? ""} onChange={(e) => patch(i, { duration_min: num(e.target.value) })} /></label>
            </div>
          )}
          <label className={styles.field}><span>Indicación</span>
            <input value={it.instructions} onChange={(e) => patch(i, { instructions: e.target.value })} /></label>
        </div>
      ))}
      <div className={styles.addRow}>
        <select id={pickId} aria-label="Agregar ejercicio" value={pick} onChange={(e) => setPick(e.target.value)}>
          <option value="">— Elegir ejercicio del maestro —</option>
          {options.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}{a.areas.some((x) => x.id === areaId) ? "" : ` (${a.areas.map((x) => x.name).join(", ")})`}
            </option>
          ))}
        </select>
        <button type="button" className={styles.addBtn} disabled={!pick} onClick={add}>
          <Plus size={15} aria-hidden="true" /> Agregar
        </button>
      </div>
    </div>
  );
}

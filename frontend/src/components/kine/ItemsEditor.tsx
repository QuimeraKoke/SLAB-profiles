"use client";

import React, { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";

import { type KineActivity, type ProtocolItem, defaultsFrom, groupByCategory } from "@/lib/kinePlan";
import styles from "./ItemsEditor.module.css";

/** Lista ordenada de ejercicios con su prescripción — la misma en un
 *  protocolo y en una tarea: elegir del maestro, ajustar series/reps/carga o
 *  duración, reordenar y quitar. */

const num = (v: string) => (v === "" ? null : Number(v));

export default function ItemsEditor({
  items, onChange, activities, areaId, loadUnits, categories = [], pickId = "items-pick",
}: {
  items: ProtocolItem[];
  onChange: (items: ProtocolItem[]) => void;
  activities: KineActivity[];
  /** El selector muestra sólo los ejercicios de esta área. */
  areaId: string;
  loadUnits: string[];
  /** Orden de las categorías del maestro (`meta.categories`). */
  categories?: string[];
  pickId?: string;
}) {
  const [pick, setPick] = useState("");
  const [cat, setCat] = useState("");
  // Sólo los ejercicios del área elegida arriba (la de la tarea o etapa), por
  // categoría. Un área sin ejercicios en el maestro muestra todos.
  const groups = useMemo(() => {
    const inArea = activities.filter((a) => a.areas.some((x) => x.id === areaId));
    const list = inArea.length ? inArea : activities;
    return groupByCategory([...list].sort((a, b) => a.name.localeCompare(b.name)), categories);
  }, [activities, areaId, categories]);
  // La categoría elegida deja de valer si cambia el área y ya no existe en ella.
  const catSel = groups.some(([k]) => k === cat) ? cat : "";
  const shown = catSel ? groups.filter(([k]) => k === catSel) : groups;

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
              <label className={styles.field}><span>Bloque</span>
                <input value={it.block ?? ""} placeholder="A1" maxLength={8} onChange={(e) => patch(i, { block: e.target.value })} /></label>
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
              <label className={styles.field}><span>Carga (texto)</span>
                <input value={it.load_text ?? ""} placeholder="Banda morada" maxLength={60} onChange={(e) => patch(i, { load_text: e.target.value })} /></label>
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
        {groups.length > 1 && (
          <select aria-label="Categoría del ejercicio" className={styles.catSelect} value={catSel}
            onChange={(e) => { setCat(e.target.value); setPick(""); }}>
            <option value="">Todas las categorías</option>
            {groups.map(([k, list]) => <option key={k} value={k}>{k} ({list.length})</option>)}
          </select>
        )}
        <select id={pickId} aria-label="Agregar ejercicio" value={pick} onChange={(e) => setPick(e.target.value)}>
          <option value="">— Elegir ejercicio del maestro —</option>
          {shown.map(([k, list]) => (
            <optgroup key={k} label={k}>
              {list.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}{a.areas.some((x) => x.id === areaId) ? "" : ` (${a.areas.map((x) => x.name).join(", ")})`}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
        <button type="button" className={styles.addBtn} disabled={!pick} onClick={add}>
          <Plus size={15} aria-hidden="true" /> Agregar
        </button>
      </div>
    </div>
  );
}

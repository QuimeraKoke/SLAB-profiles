"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";

import { ApiError } from "@/lib/api";
import { useToast } from "@/components/ui/Toast/Toast";
import {
  type CycleBody, type CyclesMeta, type KineCycleFull,
  addDaysIso, ddmm, dowLong, fetchCyclesMeta, saveCycle,
} from "@/lib/kinePlan";
import styles from "./Sheet.module.css";

/** Formulario del plan de la semana de un jugador (microciclo): rango de
 *  fechas, encabezado, objetivo, restricciones y el plan de cada día. Se usa
 *  en la hoja del microciclo y en el modal «Plan semana» de la grilla. */

export const LEVELS: { value: string; label: string }[] = [
  { value: "alta", label: "Carga Alta / Intensiva" },
  { value: "media_alta", label: "Carga Media-Alta" },
  { value: "moderada", label: "Carga Moderada" },
  { value: "baja", label: "Carga Baja / Técnica" },
  { value: "recuperacion", label: "Recuperación / Descarga" },
  { value: "evaluacion", label: "Evaluación / Test" },
  { value: "descanso", label: "Descanso" },
];

/** Lugares frecuentes; el resto va en «Otro». Se guarda como texto «A + B». */
export const PLACES = ["Clínica", "Gimnasio", "Cancha", "Campo Ind.", "Piscina"];
const SEP = " + ";

function splitPlaces(v: string): { on: string[]; other: string } {
  const parts = v.split("+").map((x) => x.trim()).filter(Boolean);
  const known = (x: string) => PLACES.find((p) => p.toLowerCase() === x.toLowerCase());
  return {
    on: parts.map(known).filter((x): x is string => !!x),
    other: parts.filter((x) => !known(x)).join(SEP),
  };
}

function PlacesPicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { on, other } = splitPlaces(value);
  const [otherOn, setOtherOn] = useState(other !== "");
  const [otherText, setOtherText] = useState(other);
  const otherRef = useRef<HTMLInputElement>(null);
  const emit = (sel: string[], o: boolean, txt: string) =>
    onChange([...PLACES.filter((p) => sel.includes(p)), ...(o && txt.trim() ? [txt.trim()] : [])].join(SEP).slice(0, 120));
  return (
    <fieldset className={styles.places}>
      <legend>Lugar</legend>
      {PLACES.map((p) => (
        <label key={p} className={styles.place}>
          <input type="checkbox" checked={on.includes(p)}
            onChange={(e) => emit(e.target.checked ? [...on, p] : on.filter((x) => x !== p), otherOn, otherText)} />
          {p}
        </label>
      ))}
      <label className={styles.place}>
        <input type="checkbox" checked={otherOn}
          onChange={(e) => {
            setOtherOn(e.target.checked); emit(on, e.target.checked, otherText);
            if (e.target.checked) requestAnimationFrame(() => otherRef.current?.focus());
          }} />
        Otro
      </label>
      {otherOn && (
        <input className={styles.placeOther} value={otherText} maxLength={60} placeholder="¿Dónde?" aria-label="Otro lugar" ref={otherRef}
          onChange={(e) => { setOtherText(e.target.value); emit(on, true, e.target.value); }} />
      )}
    </fieldset>
  );
}

interface DayDraft { date: string; label: string; load_level: string; objective: string; location: string; rpe: string }

export function range(a: string, b: string): string[] {
  const out: string[] = [];
  for (let d = a; d <= b && out.length < 31; d = addDaysIso(d, 1)) out.push(d);
  return out;
}

function todayIso(): string {
  const n = new Date();
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, "0")}-${String(n.getDate()).padStart(2, "0")}`;
}

export function fmtDate(iso: string): string {
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
}

export default function CycleForm({ playerId, cycle, start, end, onSaved, onCancel, inModal = false }: {
  playerId: string;
  /** Microciclo a editar; null = nuevo. */
  cycle: KineCycleFull | null;
  /** Rango por defecto de uno nuevo (si no, hoy + 6 días). */
  start?: string;
  end?: string;
  onSaved: (c: KineCycleFull) => void;
  onCancel: () => void;
  /** Dentro de un modal: sin título propio (lo pone el modal). */
  inModal?: boolean;
}) {
  const { toast } = useToast();
  const s0 = cycle?.start_date ?? start ?? todayIso();
  const [from, setFrom] = useState(s0);
  const [to, setTo] = useState(cycle?.end_date ?? end ?? addDaysIso(s0, 6));
  const [f, setF] = useState(() => ({
    title: cycle?.title ?? "", phase: cycle?.phase ?? "", rtp_status: cycle?.rtp_status ?? "",
    responsible: cycle?.responsible ?? "", central_objective: cycle?.central_objective ?? "",
    availability: cycle?.availability ?? "", progression_criterion: cycle?.progression_criterion ?? "",
    next_projection: cycle?.next_projection ?? "",
  }));
  const [days, setDays] = useState<Record<string, DayDraft>>(() => Object.fromEntries((cycle?.days ?? []).map((d) => [d.date, {
    date: d.date, label: d.label, load_level: d.load_level, objective: d.objective, location: d.location,
    rpe: d.target_rpe != null ? String(d.target_rpe) : "",
  }])));
  const [meta, setMeta] = useState<CyclesMeta | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const mdFilled = useRef(new Set<string>());

  // Sugerencias MD y lesión para el rango que se está editando.
  useEffect(() => {
    if (!playerId || !from || !to || to < from) return;
    let cancelled = false;
    fetchCyclesMeta(playerId, from, to).then((m) => {
      if (cancelled) return;
      setMeta(m); setError(null);
      // Etiqueta MD por defecto (sale de los partidos); solo una vez por fecha,
      // así no vuelve a aparecer si alguien la borra a propósito.
      const fresh = m.days.filter((x) => x.md && !mdFilled.current.has(x.date));
      fresh.forEach((x) => mdFilled.current.add(x.date));
      if (fresh.length) setDays((prev) => {
        const next = { ...prev };
        for (const x of fresh) {
          if (!next[x.date]?.label) {
            next[x.date] = { ...(next[x.date] ?? { date: x.date, load_level: "", objective: "", location: "", rpe: "" }), label: x.md };
          }
        }
        return next;
      });
    })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "Rango inválido."); });
    return () => { cancelled = true; };
  }, [playerId, from, to]);

  const dates = useMemo(() => (to >= from ? range(from, to) : []), [from, to]);
  const mdOf = useMemo(() => Object.fromEntries((meta?.days ?? []).map((d) => [d.date, d])), [meta]);
  const dayOf = (d: string): DayDraft => days[d] ?? { date: d, label: "", load_level: "", objective: "", location: "", rpe: "" };
  const patchDay = (d: string, p: Partial<DayDraft>) => setDays((prev) => ({ ...prev, [d]: { ...dayOf(d), ...p } }));

  const save = async () => {
    setError(null);
    if (to < from) { setError("El término no puede ser antes del inicio."); return; }
    const out: CycleBody["days"] = [];
    for (const d of dates) {
      const x = dayOf(d);
      const rpe = x.rpe === "" ? null : Number(x.rpe);
      if (rpe != null && (Number.isNaN(rpe) || rpe < 0 || rpe > 10)) { setError(`${ddmm(d)}: el RPE va de 0 a 10.`); return; }
      if (x.label || x.load_level || x.objective || x.location || rpe != null) {
        out.push({ date: d, label: x.label, load_level: x.load_level, objective: x.objective, location: x.location, target_rpe: rpe });
      }
    }
    setSaving(true);
    try {
      const c = await saveCycle({ player_id: playerId, start_date: from, end_date: to, ...f, days: out }, cycle?.id);
      toast.success(cycle ? "Plan de la semana guardado." : "Plan de la semana creado.");
      onSaved(c);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No se pudo guardar.");
    } finally {
      setSaving(false);
    }
  };

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setF({ ...f, [k]: e.target.value });
  const inj = meta?.injuries.find((x) => x.episode_id === meta.injury_day?.episode_id);

  return (
    <div className={inModal ? styles.formInModal : styles.page}>
      {!inModal && (
        <header className={styles.toolbar}>
          <h1 className={styles.h1}>{cycle ? "Editar microciclo" : "Nuevo microciclo"}{cycle ? ` · ${cycle.player.name}` : ""}</h1>
        </header>
      )}
      {error && <div className={styles.error} role="alert">{error}</div>}
      {inj && (
        <p className={styles.muted}>
          Lesión vigente: <strong>{inj.title}</strong> desde el {fmtDate(inj.inicio)}
          {meta?.injury_day ? ` · el plan parte en el día ${meta.injury_day.day} (Sem. ${meta.injury_day.week})` : ""}.
        </p>
      )}
      <section className={styles.card}>
        <div className={styles.formGrid}>
          <label className={styles.field}><span>Inicio</span>
            <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <label className={styles.field}><span>Término</span>
            <input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} /></label>
          <label className={styles.field}><span>Nombre (opcional)</span>
            <input value={f.title} maxLength={80} placeholder="Microciclo 4" onChange={set("title")} /></label>
          <label className={styles.field}><span>Fase actual</span>
            <input value={f.phase} maxLength={80} placeholder="Fase I" onChange={set("phase")} /></label>
          <label className={styles.field}><span>Estado plantel (RTP)</span>
            <input value={f.rtp_status} maxLength={80} placeholder="Campo individual (RTP 1)" onChange={set("rtp_status")} /></label>
          <label className={styles.field}><span>Kinesiólogo responsable</span>
            <input value={f.responsible} maxLength={120} placeholder="Kinésica-Física" onChange={set("responsible")} /></label>
          <label className={`${styles.field} ${styles.span2}`}><span>Objetivo central de la semana</span>
            <textarea rows={3} value={f.central_objective} onChange={set("central_objective")} /></label>
          <label className={`${styles.field} ${styles.span2}`}><span>Disponibilidad y restricciones para el cuerpo técnico</span>
            <textarea rows={2} value={f.availability} onChange={set("availability")} /></label>
        </div>
      </section>

      <section className={styles.card}>
        <h2 className={styles.h2}>Estructura diaria ({dates.length} días)</h2>
        <p className={styles.muted}>La etiqueta viene con el día respecto al partido (MD-2, MD, MD+1…) y puedes cambiarla (OFR 4…). Los días sin nada quedan sin plan.</p>
        {dates.map((d, i) => {
          const x = dayOf(d);
          const md = mdOf[d];
          return (
            <div key={d} className={styles.dayEdit}>
              <div>
                <strong>Día {i + 1}</strong>
                <div className={styles.muted}>{dowLong(d)} {ddmm(d)}</div>
                {md?.match && <div className={styles.match}>{md.match}</div>}
              </div>
              <label className={styles.field}><span>Etiqueta</span>
                <input value={x.label} maxLength={20} placeholder={md?.md || "OFR 1"} onChange={(e) => patchDay(d, { label: e.target.value })} /></label>
              <label className={styles.field}><span>Carga</span>
                <select value={x.load_level} onChange={(e) => patchDay(d, { load_level: e.target.value })}>
                  <option value="">—</option>
                  {LEVELS.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
                </select></label>
              <label className={styles.field}><span>RPE</span>
                <input type="number" min={0} max={10} inputMode="numeric" value={x.rpe} onChange={(e) => patchDay(d, { rpe: e.target.value })} /></label>
              <PlacesPicker value={x.location} onChange={(v) => patchDay(d, { location: v })} />
              <label className={`${styles.field} ${styles.objective}`}><span>Objetivo / comentario del día</span>
                <textarea rows={2} value={x.objective} onChange={(e) => patchDay(d, { objective: e.target.value })} /></label>
            </div>
          );
        })}
      </section>

      <section className={styles.card}>
        <div className={styles.formGrid}>
          <label className={`${styles.field} ${styles.span2}`}><span>Criterio de progresión / hito de control</span>
            <textarea rows={2} value={f.progression_criterion} onChange={set("progression_criterion")} /></label>
          <label className={`${styles.field} ${styles.span2}`}><span>Proyección próxima semana</span>
            <textarea rows={2} value={f.next_projection} onChange={set("next_projection")} /></label>
        </div>
      </section>

      <div className={styles.actions}>
        <button type="button" className={styles.secondaryBtn} onClick={onCancel}>Cancelar</button>
        <button type="button" className={styles.primaryBtn} disabled={saving} onClick={save}>
          {saving ? "Guardando…" : "Guardar plan"}
        </button>
      </div>
    </div>
  );
}

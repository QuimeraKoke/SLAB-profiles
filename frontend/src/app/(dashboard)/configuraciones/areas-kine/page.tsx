"use client";

import React, { useEffect, useState } from "react";
import { Plus, Users } from "lucide-react";

import { ApiError } from "@/lib/api";
import Modal from "@/components/ui/Modal/Modal";
import { useToast } from "@/components/ui/Toast/Toast";
import KineConfigTabs from "@/components/kine/KineConfigTabs";
import {
  type AreaIn,
  type KineArea,
  type KineMeta,
  fetchDepartments,
  fetchKineMeta,
  fetchStaff,
  saveArea,
} from "@/lib/kinePlan";
import styles from "../ejercicios/page.module.css";
import own from "./page.module.css";

/** Administración › Configuración kinésica › Áreas y responsables (PLAN §6).
 *  Los responsables de un área la planifican y marcan; si un área no tiene
 *  responsables, la planifica quien tenga acceso a su departamento. La
 *  coordinación kinésica ve y edita todo. */

const COLORS = ["#4f46e5", "#0891b2", "#16a34a", "#0d9488", "#c026d3", "#ea580c", "#dc2626", "#ca8a04", "#475569"];

export default function AreasKinePage() {
  const { toast } = useToast();
  const [meta, setMeta] = useState<KineMeta | null>(null);
  const [staff, setStaff] = useState<{ id: number; name: string }[]>([]);
  const [depts, setDepts] = useState<{ id: string; name: string }[]>([]);
  const [editing, setEditing] = useState<KineArea | "new" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    fetchKineMeta().then(setMeta).catch((e) => setError(e instanceof ApiError ? e.message : "No se pudo cargar."));
  }, [reload]);
  useEffect(() => {
    fetchStaff().then((r) => setStaff(r.staff)).catch(() => {});
    fetchDepartments().then((r) => setDepts(r.departments)).catch(() => {});
  }, []);

  if (meta && !meta.can_coordinate) {
    return <div className={styles.page}><p className={styles.muted}>Solo la coordinación kinésica configura las áreas.</p></div>;
  }

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <div>
          <h1 className={styles.h1}><Users size={20} aria-hidden="true" /> Áreas y responsables</h1>
          <p className={styles.sub}>
            Cada área la planifican y marcan sus responsables, y sus tareas les aparecen en «Mi día». Toda área
            activa necesita al menos un responsable. La coordinación kinésica ve y edita todas.
          </p>
        </div>
        <div className={styles.headerActions}>
          <button type="button" className={styles.primaryBtn} onClick={() => setEditing("new")}>
            <Plus size={15} aria-hidden="true" /> Nueva área
          </button>
        </div>
      </header>
      <KineConfigTabs />
      {error && <div className={styles.error} role="alert">{error}</div>}
      {meta && (() => {
        const missing = meta.areas.filter((a) => a.is_active && a.responsables.length === 0);
        return (
          <>
            {missing.length > 0 && (
              <div className={own.warn} role="status">
                <strong>Sin responsable:</strong> {missing.map((a) => a.name).join(", ")}. Asígnales al menos uno:
                sin responsable, sus tareas no le aparecen a nadie en «Mi día».
              </div>
            )}
            <div className={meta.coordinators.length ? own.info : own.warn} role="status">
              {meta.coordinators.length ? (
                <><strong>Ven todas las áreas</strong> (Coordinación kinésica): {meta.coordinators.map((u) => u.name).join(", ")}.</>
              ) : (
                <><strong>Nadie ve todas las áreas.</strong> Da el permiso «Coordinación kinésica» a al menos una persona
                  en Administración › Usuarios.</>
              )}
            </div>
          </>
        );
      })()}
      {!meta ? <p className={styles.muted}>Cargando…</p> : (
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">Área</th>
                <th scope="col">Departamento</th>
                <th scope="col">Responsables</th>
              </tr>
            </thead>
            <tbody>
              {meta.areas.map((a) => (
                <tr key={a.id} className={a.is_active ? undefined : styles.inactiveRow}>
                  <td>
                    <button type="button" className={styles.linkBtn} onClick={() => setEditing(a)}>
                      <span className={styles.dot} style={{ background: a.color, marginRight: 8 }} aria-hidden="true" />
                      {a.name}
                    </button>
                    {!a.is_active && <span className={styles.badge}>desactivada</span>}
                  </td>
                  <td>{a.department ?? <span className={styles.muted}>—</span>}</td>
                  <td>
                    {a.responsables.length
                      ? a.responsables.map((r) => r.name).join(", ")
                      : a.is_active
                        ? <span className={own.missing}>Sin responsable: asigna uno</span>
                        : <span className={styles.muted}>—</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {editing && (
        <AreaModal
          initial={editing === "new" ? null : editing}
          staff={staff}
          depts={depts}
          onClose={() => setEditing(null)}
          onSaved={(msg) => { toast.success(msg); setEditing(null); setReload((n) => n + 1); }}
        />
      )}
    </div>
  );
}

function AreaModal({ initial, staff, depts, onClose, onSaved }: {
  initial: KineArea | null; staff: { id: number; name: string }[]; depts: { id: string; name: string }[];
  onClose: () => void; onSaved: (msg: string) => void;
}) {
  const [f, setF] = useState<AreaIn>(() => ({
    name: initial?.name ?? "",
    color: initial?.color ?? COLORS[0],
    department_id: depts.find((d) => d.name === initial?.department)?.id ?? null,
    responsable_ids: initial?.responsables.map((r) => r.id) ?? [],
    is_active: initial?.is_active ?? true,
  }));
  const [q, setQ] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const toggle = (id: number) => setF((x) => ({
    ...x,
    responsable_ids: x.responsable_ids.includes(id) ? x.responsable_ids.filter((i) => i !== id) : [...x.responsable_ids, id],
  }));
  const shown = staff.filter((s) => s.name.toLowerCase().includes(q.trim().toLowerCase()));

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!f.name.trim()) {
      setError("Falta el nombre.");
      document.getElementById("area-name")?.focus();
      return;
    }
    if (f.is_active && f.responsable_ids.length === 0) {
      setError("Elige al menos un responsable: toda área activa necesita uno.");
      document.getElementById("area-people")?.focus();
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await saveArea(f, initial?.id);
      onSaved(initial ? "Área actualizada." : "Área creada.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo guardar.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal open title={initial ? `Editar · ${initial.name}` : "Nueva área"} onClose={onClose} fullScreenOnMobile>
      <form className={styles.form} onSubmit={submit} noValidate>
        {error && <div id="area-error" className={styles.error} role="alert">{error}</div>}
        <div className={styles.grid}>
          <label className={styles.field}><span>Nombre *</span>
            <input id="area-name" value={f.name} maxLength={60}
              aria-invalid={(error !== null && !f.name.trim()) || undefined}
              aria-describedby={error ? "area-error" : undefined}
              onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className={styles.field}><span>Departamento</span>
            <select value={f.department_id ?? ""} onChange={(e) => setF({ ...f, department_id: e.target.value || null })}>
              <option value="">— Ninguno —</option>
              {depts.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </select></label>
        </div>
        <fieldset className={own.colors}>
          <legend>Color</legend>
          {COLORS.map((c) => (
            <label key={c} className={own.swatch} style={{ background: c }} title={c}>
              <input type="radio" name="color" checked={f.color === c} onChange={() => setF({ ...f, color: c })} aria-label={`Color ${c}`} />
            </label>
          ))}
        </fieldset>
        <fieldset id="area-people" tabIndex={-1} className={own.people}
          aria-invalid={(error !== null && f.is_active && f.responsable_ids.length === 0) || undefined}
          aria-describedby={error ? "area-error" : undefined}>
          <legend>Responsables * ({f.responsable_ids.length})</legend>
          <input type="search" className={styles.search} placeholder="Buscar persona…" aria-label="Buscar persona"
            value={q} onChange={(e) => setQ(e.target.value)} />
          <div className={own.peopleList}>
            {shown.map((s) => (
              <label key={s.id} className={own.person}>
                <input type="checkbox" checked={f.responsable_ids.includes(s.id)} onChange={() => toggle(s.id)} />
                {s.name}
              </label>
            ))}
          </div>
        </fieldset>
        {initial && (
          <label className={styles.check}>
            <input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />
            Activa
          </label>
        )}
        <div className={styles.actions}>
          <button type="button" className={styles.secondaryBtn} onClick={onClose}>Cancelar</button>
          <button type="submit" className={styles.primaryBtn} disabled={saving}>{saving ? "Guardando…" : "Guardar"}</button>
        </div>
      </form>
    </Modal>
  );
}

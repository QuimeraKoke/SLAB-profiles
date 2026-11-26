"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ClipboardList, Plus } from "lucide-react";

import { ApiError } from "@/lib/api";
import Modal from "@/components/ui/Modal/Modal";
import { useToast } from "@/components/ui/Toast/Toast";
import KineConfigTabs from "@/components/kine/KineConfigTabs";
import ItemsEditor from "@/components/kine/ItemsEditor";
import {
  type KineActivity,
  type KineMeta,
  type KineProtocol,
  type ProtocolIn,
  type ProtocolItem,
  fetchActivities,
  fetchKineMeta,
  fetchProtocols,
  prescriptionLabel,
  saveProtocol,
} from "@/lib/kinePlan";
import styles from "../ejercicios/page.module.css";
import own from "./page.module.css";

/** Administración › Configuración kinésica › Protocolos (PLAN §4).
 *  Plantillas reutilizables: lista ordenada de ejercicios del maestro con su
 *  prescripción. Se aplican a varios jugadores al planificar la semana. */

function ProtocolosInner() {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const { toast } = useToast();
  const area = sp.get("area") ?? "";
  const inactive = sp.get("inactivos") === "1";
  const setUrl = useCallback((patch: Record<string, string>) => {
    const qs = new URLSearchParams(sp.toString());
    for (const [k, v] of Object.entries(patch)) { if (v) qs.set(k, v); else qs.delete(k); }
    router.replace(`${pathname}?${qs}`, { scroll: false });
  }, [sp, router, pathname]);

  const [meta, setMeta] = useState<KineMeta | null>(null);
  const [protocols, setProtocols] = useState<KineProtocol[] | null>(null);
  const [activities, setActivities] = useState<KineActivity[]>([]);
  const [editing, setEditing] = useState<KineProtocol | "new" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    fetchKineMeta().then(setMeta).catch((e) => setError(e instanceof ApiError ? e.message : "No se pudo cargar."));
    fetchActivities({}).then((r) => setActivities(r.activities)).catch(() => {});
  }, []);
  useEffect(() => {
    let cancelled = false;
    fetchProtocols({ area, includeInactive: inactive })
      .then((r) => { if (!cancelled) setProtocols(r.protocols); })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar."); });
    return () => { cancelled = true; };
  }, [area, inactive, reload]);

  const editable = new Set(meta?.editable_area_ids ?? []);
  const canCreate = editable.size > 0;

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <div>
          <h1 className={styles.h1}><ClipboardList size={20} aria-hidden="true" /> Protocolos</h1>
          <p className={styles.sub}>
            Plantillas con los ejercicios y su prescripción. Al planificar la semana se aplican a varios
            jugadores de una vez y se ajustan por jugador.
          </p>
        </div>
        {canCreate && (
          <div className={styles.headerActions}>
            <button type="button" className={styles.primaryBtn} onClick={() => setEditing("new")}>
              <Plus size={15} aria-hidden="true" /> Nuevo protocolo
            </button>
          </div>
        )}
      </header>
      <KineConfigTabs />

      <div className={styles.filters}>
        <select aria-label="Área" value={area} onChange={(e) => setUrl({ area: e.target.value })}>
          <option value="">Todas las áreas</option>
          {meta?.areas.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select>
        <label className={styles.check}>
          <input type="checkbox" checked={inactive} onChange={(e) => setUrl({ inactivos: e.target.checked ? "1" : "" })} />
          Mostrar desactivados
        </label>
      </div>

      {error && <div className={styles.error} role="alert">{error}</div>}
      {!protocols ? <p className={styles.muted}>Cargando…</p> : protocols.length === 0 ? (
        <div className={styles.empty}>
          Todavía no hay protocolos{area ? " en esta área" : ""}.
          {canCreate && " Crea el primero con «Nuevo protocolo» (los ejercicios salen del maestro)."}
        </div>
      ) : (
        <div className={own.cards}>
          {protocols.map((p) => {
            const canEdit = editable.has(p.area.id);
            return (
              <article key={p.id} className={`${own.card} ${p.is_active ? "" : own.inactive}`}>
                <header className={own.cardHead}>
                  <span className={styles.areaChip}>
                    <span className={styles.dot} style={{ background: p.area.color }} aria-hidden="true" />{p.area.name}
                  </span>
                  {!p.is_active && <span className={styles.badge}>desactivado</span>}
                </header>
                <h2 className={own.cardTitle}>
                  {canEdit ? <button type="button" className={styles.linkBtn} onClick={() => setEditing(p)}>{p.name}</button> : p.name}
                </h2>
                {p.objective && <p className={own.meta}>{p.objective}</p>}
                {(p.when || p.audience) && (
                  <p className={own.meta}>{[p.when, p.audience].filter(Boolean).join(" · ")}</p>
                )}
                <ol className={own.items}>
                  {p.items.map((it) => (
                    <li key={it.id}>
                      <span>{it.activity_name}</span>
                      <span className={own.presc}>{prescriptionLabel(it)}</span>
                    </li>
                  ))}
                </ol>
              </article>
            );
          })}
        </div>
      )}

      {editing && meta && (
        <ProtocolModal
          meta={meta}
          activities={activities}
          initial={editing === "new" ? null : editing}
          defaultArea={area}
          onClose={() => setEditing(null)}
          onSaved={(msg) => { toast.success(msg); setEditing(null); setReload((n) => n + 1); }}
        />
      )}
    </div>
  );
}

function ProtocolModal({ meta, activities, initial, defaultArea, onClose, onSaved }: {
  meta: KineMeta; activities: KineActivity[]; initial: KineProtocol | null; defaultArea: string;
  onClose: () => void; onSaved: (msg: string) => void;
}) {
  const editableAreas = meta.areas.filter((a) => meta.editable_area_ids.includes(a.id) && (a.is_active || a.id === initial?.area.id));
  const [f, setF] = useState(() => ({
    name: initial?.name ?? "", area_id: initial?.area.id ?? (editableAreas.find((a) => a.id === defaultArea)?.id ?? editableAreas[0]?.id ?? ""),
    objective: initial?.objective ?? "", when: initial?.when ?? "", audience: initial?.audience ?? "",
    progression: initial?.progression ?? "", is_active: initial?.is_active ?? true,
  }));
  const [items, setItems] = useState<ProtocolItem[]>(initial?.items ?? []);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const missing = !f.name.trim() ? "Falta el nombre." : !f.area_id ? "Elige el área." : items.length === 0 ? "Agrega al menos un ejercicio." : null;
    if (missing) {
      setError(missing);
      document.getElementById(!f.name.trim() ? "pr-name" : items.length === 0 ? "pr-pick" : "pr-area")?.focus();
      return;
    }
    setSaving(true);
    setError(null);
    const body: ProtocolIn = {
      ...f,
      items: items.map(({ activity_id, sets, reps, duration_min, load, load_unit, rest_sec, instructions }) =>
        ({ activity_id, sets, reps, duration_min, load, load_unit, rest_sec, instructions })),
    };
    try {
      await saveProtocol(body, initial?.id);
      onSaved(initial ? "Protocolo actualizado." : "Protocolo creado.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo guardar.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal open title={initial ? `Editar · ${initial.name}` : "Nuevo protocolo"} onClose={onClose} fullScreenOnMobile>
      <form className={styles.form} onSubmit={submit} noValidate>
        {error && <div id="pr-error" className={styles.error} role="alert">{error}</div>}
        <div className={styles.grid}>
          <label className={styles.field}><span>Nombre *</span>
            <input id="pr-name" value={f.name} maxLength={120} placeholder="Prevención isquios"
              aria-invalid={(error !== null && !f.name.trim()) || undefined}
              aria-describedby={error ? "pr-error" : undefined}
              onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className={styles.field}><span>Área *</span>
            <select id="pr-area" value={f.area_id} onChange={(e) => setF({ ...f, area_id: e.target.value })}>
              {editableAreas.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select></label>
        </div>
        <label className={styles.field}><span>Objetivo</span>
          <input value={f.objective} onChange={(e) => setF({ ...f, objective: e.target.value })} /></label>
        <div className={styles.grid}>
          <label className={styles.field}><span>Cuándo se aplica</span>
            <input value={f.when} placeholder="MD-4 y MD-3 · post-partido MD+1" onChange={(e) => setF({ ...f, when: e.target.value })} /></label>
          <label className={styles.field}><span>A quién</span>
            <input value={f.audience} placeholder="Todo el plantel · defensas" onChange={(e) => setF({ ...f, audience: e.target.value })} /></label>
        </div>

        <fieldset className={own.itemsBox}>
          <legend>Ejercicios *</legend>
          <ItemsEditor items={items} onChange={setItems} activities={activities} areaId={f.area_id}
            loadUnits={meta.load_units} pickId="pr-pick" />
        </fieldset>

        <label className={styles.field}><span>Progresión</span>
          <textarea rows={2} value={f.progression} placeholder="Sem 1-2: 3×5 · sem 3-4: 3×6 · luego con chaleco"
            onChange={(e) => setF({ ...f, progression: e.target.value })} /></label>
        {initial && (
          <label className={styles.check}>
            <input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />
            Activo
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

export default function ProtocolosPage() {
  return <Suspense fallback={null}><ProtocolosInner /></Suspense>;
}

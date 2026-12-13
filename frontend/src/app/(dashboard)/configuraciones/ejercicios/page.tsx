"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ChevronDown, ChevronRight, Download, Dumbbell, Plus, Upload } from "lucide-react";

import { ApiError } from "@/lib/api";
import Modal from "@/components/ui/Modal/Modal";
import { useToast } from "@/components/ui/Toast/Toast";
import KineConfigTabs from "@/components/kine/KineConfigTabs";
import {
  type ImportPreview,
  type KineActivity,
  type KineActivityIn,
  type KineMeta,
  downloadActivitiesTemplate,
  fetchActivities,
  fetchKineMeta,
  groupByCategory,
  importActivities,
  prescriptionLabel,
  saveActivity,
} from "@/lib/kinePlan";
import styles from "./page.module.css";

/** Administración › Maestro de ejercicios (PLAN_PLANIFICACION_KINE.md §5.1).
 *  El catálogo de ejercicios y tratamientos con que cada área planifica.
 *  Filtros en la URL. Lo edita la coordinación kinésica. */

const KIND_LABEL: Record<string, string> = { series: "Series", tiempo: "Tiempo", tarea: "Tarea" };

function blank(): KineActivityIn {
  return {
    name: "", area_ids: [], kind: "series", category: "", region: "", tags: [], sets: null, reps: "", duration_min: null,
    load: null, load_unit: "", load_text: "", rest_sec: null, equipment: "", instructions: "", media_url: "", easier: "",
    harder: "", notes: "", is_active: true,
  };
}

function MaestroInner() {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const { toast } = useToast();
  const q = sp.get("q") ?? "";
  const area = sp.get("area") ?? "";
  const kind = sp.get("tipo") ?? "";
  const category = sp.get("categoria") ?? "";
  const inactive = sp.get("inactivos") === "1";

  const setUrl = useCallback((patch: Record<string, string>) => {
    const qs = new URLSearchParams(sp.toString());
    for (const [k, v] of Object.entries(patch)) { if (v) qs.set(k, v); else qs.delete(k); }
    router.replace(`${pathname}?${qs}`, { scroll: false });
  }, [sp, router, pathname]);

  const [meta, setMeta] = useState<KineMeta | null>(null);
  const [items, setItems] = useState<KineActivity[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<KineActivity | "new" | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [search, setSearch] = useState(q);
  const [reload, setReload] = useState(0);
  // Grupos abiertos (estado de vista, no filtro). Con búsqueda o filtros se
  // abren todos: lo que queda ya es corto.
  const [open, setOpen] = useState<Set<string>>(new Set());
  const filtered = Boolean(q || area || kind || category);
  // Área › Categoría: cada área (en su orden) con sus ejercicios por categoría.
  // Un ejercicio de dos áreas aparece en ambas.
  const sections = useMemo(() => {
    if (!items || !meta) return [];
    return meta.areas
      .map((ar) => {
        const list = items.filter((a) => a.areas.some((x) => x.id === ar.id));
        return { area: ar, count: list.length, groups: groupByCategory(list, meta.categories) };
      })
      .filter((s) => s.count > 0);
  }, [items, meta]);
  const allKeys = useMemo(() => sections.flatMap((s) => s.groups.map(([c]) => `${s.area.id}|${c}`)), [sections]);
  const allOpen = allKeys.length > 0 && allKeys.every((k) => open.has(k));
  const isOpen = (k: string) => filtered || allKeys.length === 1 || open.has(k);
  const toggle = (k: string) => setOpen((s) => {
    const n = new Set(s);
    if (n.has(k)) n.delete(k); else n.add(k);
    return n;
  });

  useEffect(() => {
    fetchKineMeta().then(setMeta).catch((e) => setError(e instanceof ApiError ? e.message : "No se pudo cargar."));
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetchActivities({ q, area, kind, category, includeInactive: inactive })
      .then((r) => { if (!cancelled) setItems(r.activities); })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar."); });
    return () => { cancelled = true; };
  }, [q, area, kind, category, inactive, reload]);

  // Búsqueda: escribe libre y se aplica a la URL con una pequeña pausa.
  useEffect(() => {
    const t = setTimeout(() => { if (search !== q) setUrl({ q: search }); }, 300);
    return () => clearTimeout(t);
  }, [search, q, setUrl]);

  const canEdit = meta?.can_coordinate ?? false;

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <div>
          <h1 className={styles.h1}><Dumbbell size={20} aria-hidden="true" /> Maestro de ejercicios</h1>
          <p className={styles.sub}>
            Ejercicios y tratamientos con que cada área kinésica planifica. La prescripción es la de por defecto:
            al planificar se ajusta por jugador.
          </p>
        </div>
        {canEdit && (
          <div className={styles.headerActions}>
            <button type="button" className={styles.secondaryBtn}
              onClick={() => downloadActivitiesTemplate().catch(() => toast.error("No se pudo descargar la plantilla."))}>
              <Download size={15} aria-hidden="true" /> Plantilla Excel
            </button>
            <button type="button" className={styles.secondaryBtn} onClick={() => setImportOpen(true)}>
              <Upload size={15} aria-hidden="true" /> Importar
            </button>
            <button type="button" className={styles.primaryBtn} onClick={() => setEditing("new")}>
              <Plus size={15} aria-hidden="true" /> Nuevo
            </button>
          </div>
        )}
      </header>

      <KineConfigTabs />

      <div className={styles.filters}>
        <input type="search" className={styles.search} placeholder="Buscar por nombre o región…"
          aria-label="Buscar" value={search} onChange={(e) => setSearch(e.target.value)} />
        <select aria-label="Área" value={area} onChange={(e) => setUrl({ area: e.target.value })}>
          <option value="">Todas las áreas</option>
          {meta?.areas.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select>
        <select aria-label="Categoría" value={category} onChange={(e) => setUrl({ categoria: e.target.value })}>
          <option value="">Todas las categorías</option>
          {meta?.categories.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <select aria-label="Tipo" value={kind} onChange={(e) => setUrl({ tipo: e.target.value })}>
          <option value="">Todos los tipos</option>
          {meta?.kinds.map((k) => <option key={k.value} value={k.value}>{KIND_LABEL[k.value]}</option>)}
        </select>
        <label className={styles.check}>
          <input type="checkbox" checked={inactive} onChange={(e) => setUrl({ inactivos: e.target.checked ? "1" : "" })} />
          Mostrar desactivados
        </label>
      </div>

      {error && <div className={styles.error} role="alert">{error}</div>}
      {!items ? (
        <p className={styles.muted}>Cargando…</p>
      ) : items.length === 0 ? (
        <div className={styles.empty}>
          {filtered ? "Ningún ejercicio coincide con los filtros." : (
            <>Todavía no hay ejercicios. {canEdit && "Agrégalos uno a uno con «Nuevo» o en bloque con «Importar» (descarga primero la plantilla)."}</>
          )}
        </div>
      ) : (
        <>
        {!filtered && allKeys.length > 1 && (
          <div className={styles.groupTools}>
            <span className={styles.muted}>{items.length} ejercicios · {sections.length} áreas</span>
            <button type="button" className={styles.linkBtn}
              onClick={() => setOpen(allOpen ? new Set() : new Set(allKeys))}>
              {allOpen ? "Contraer todas" : "Expandir todas"}
            </button>
          </div>
        )}
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">Nombre</th>
                <th scope="col">Área</th>
                <th scope="col">Tipo</th>
                <th scope="col">Prescripción por defecto</th>
                <th scope="col">Región</th>
              </tr>
            </thead>
            {sections.map(({ area: ar, count, groups }) => (
            <React.Fragment key={ar.id}>
            <tbody>
              <tr className={styles.areaRow}>
                <th colSpan={5} scope="rowgroup">
                  <span className={styles.dot} style={{ background: ar.color }} aria-hidden="true" />
                  {ar.name} <span className={styles.groupCount}>{count}</span>
                </th>
              </tr>
            </tbody>
            {groups.map(([cat, list]) => {
              const key = `${ar.id}|${cat}`;
              return (
            <tbody key={key}>
              <tr className={styles.groupRow}>
                <th colSpan={5} scope="rowgroup">
                  <button type="button" className={styles.groupBtn} aria-expanded={isOpen(key)} onClick={() => toggle(key)}
                    disabled={filtered || allKeys.length === 1}>
                    {isOpen(key) ? <ChevronDown size={15} aria-hidden="true" /> : <ChevronRight size={15} aria-hidden="true" />}
                    {cat} <span className={styles.groupCount}>{list.length}</span>
                  </button>
                </th>
              </tr>
              {isOpen(key) && list.map((a) => (
                <tr key={a.id} className={a.is_active ? undefined : styles.inactiveRow}>
                  <td>
                    {canEdit ? (
                      <button type="button" className={styles.linkBtn} onClick={() => setEditing(a)}>{a.name}</button>
                    ) : a.name}
                    {!a.is_active && <span className={styles.badge}>desactivado</span>}
                    {a.tags.length > 0 && <div className={styles.tags}>{a.tags.join(" · ")}</div>}
                  </td>
                  <td>
                    {a.areas.map((x) => (
                      <span key={x.id} className={styles.areaChip}>
                        <span className={styles.dot} style={{ background: x.color }} aria-hidden="true" />{x.name}
                      </span>
                    ))}
                  </td>
                  <td>{KIND_LABEL[a.kind]}</td>
                  <td>{prescriptionLabel(a)}</td>
                  <td>{a.region || <span className={styles.muted}>—</span>}</td>
                </tr>
              ))}
            </tbody>
              );
            })}
            </React.Fragment>
            ))}
          </table>
        </div>
        </>
      )}

      {editing && meta && (
        <ActivityModal
          meta={meta}
          initial={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={(msg) => { toast.success(msg); setEditing(null); setReload((n) => n + 1); }}
        />
      )}
      {importOpen && (
        <ImportModal
          onClose={() => setImportOpen(false)}
          onDone={(msg) => { toast.success(msg); setImportOpen(false); setReload((n) => n + 1); }}
        />
      )}
    </div>
  );
}

function ActivityModal({ meta, initial, onClose, onSaved }: {
  meta: KineMeta; initial: KineActivity | null; onClose: () => void; onSaved: (msg: string) => void;
}) {
  const [f, setF] = useState<KineActivityIn>(() => initial
    ? { ...initial, area_ids: initial.areas.map((a) => a.id) }
    : blank());
  const [tags, setTags] = useState((initial?.tags ?? []).join(", "));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = <K extends keyof KineActivityIn>(k: K, v: KineActivityIn[K]) => setF((x) => ({ ...x, [k]: v }));
  const num = (v: string) => (v === "" ? null : Number(v));

  const nameInvalid = error !== null && !f.name.trim();
  const areasInvalid = error !== null && f.area_ids.length === 0;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!f.name.trim() || f.area_ids.length === 0) {
      setError(!f.name.trim() ? "Falta el nombre." : "Elige al menos un área.");
      document.getElementById(!f.name.trim() ? "act-name" : "act-areas")?.focus();
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await saveActivity({ ...f, tags: tags.split(",").map((t) => t.trim()).filter(Boolean) }, initial?.id);
      onSaved(initial ? "Ejercicio actualizado." : "Ejercicio creado.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo guardar.");
    } finally {
      setSaving(false);
    }
  };

  const areaChoices = useMemo(() => meta.areas.filter((a) => a.is_active || f.area_ids.includes(a.id)), [meta, f.area_ids]);

  return (
    <Modal open title={initial ? `Editar · ${initial.name}` : "Nuevo ejercicio o tratamiento"} onClose={onClose} fullScreenOnMobile>
      <form className={styles.form} onSubmit={submit} noValidate>
        {error && <div id="act-error" className={styles.error} role="alert">{error}</div>}
        <label className={styles.field}>
          <span>Nombre *</span>
          <input id="act-name" value={f.name} onChange={(e) => set("name", e.target.value)} maxLength={120}
            aria-invalid={nameInvalid || undefined} aria-describedby={nameInvalid ? "act-error" : undefined} />
        </label>
        <fieldset id="act-areas" tabIndex={-1} className={styles.areas}
          aria-invalid={areasInvalid || undefined} aria-describedby={areasInvalid ? "act-error" : undefined}>
          <legend>Área(s) *</legend>
          {areaChoices.map((a) => (
            <label key={a.id} className={f.area_ids.includes(a.id) ? styles.areaOn : styles.areaOpt}>
              <input type="checkbox" checked={f.area_ids.includes(a.id)}
                onChange={() => set("area_ids", f.area_ids.includes(a.id)
                  ? f.area_ids.filter((x) => x !== a.id) : [...f.area_ids, a.id])} />
              <span className={styles.dot} style={{ background: a.color }} aria-hidden="true" />{a.name}
            </label>
          ))}
        </fieldset>
        <div className={styles.grid}>
          <label className={styles.field}>
            <span>Tipo de prescripción *</span>
            <select value={f.kind} onChange={(e) => set("kind", e.target.value as KineActivityIn["kind"])}>
              {meta.kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
            </select>
          </label>
          <label className={styles.field}>
            <span>Categoría</span>
            <input value={f.category} list="act-categories" maxLength={60} placeholder="Elige o escribe una"
              onChange={(e) => set("category", e.target.value)} />
            <datalist id="act-categories">
              {[...new Set([...meta.categories, ...meta.category_suggestions])].map((c) => <option key={c} value={c} />)}
            </datalist>
          </label>
          <label className={styles.field}>
            <span>Región / grupo muscular</span>
            <input value={f.region} onChange={(e) => set("region", e.target.value)} />
          </label>
        </div>

        {f.kind === "series" && (
          <div className={styles.grid4}>
            <label className={styles.field}><span>Series</span>
              <input type="number" min={0} value={f.sets ?? ""} onChange={(e) => set("sets", num(e.target.value))} /></label>
            <label className={styles.field}><span>Repeticiones</span>
              <input value={f.reps} placeholder="6, 8-10, 30″" onChange={(e) => set("reps", e.target.value)} /></label>
            <label className={styles.field}><span>Carga</span>
              <input type="number" min={0} step="any" value={f.load ?? ""} onChange={(e) => set("load", num(e.target.value))} /></label>
            <label className={styles.field}><span>Unidad de carga</span>
              <select value={f.load_unit} onChange={(e) => set("load_unit", e.target.value)}>
                <option value="">—</option>
                {meta.load_units.map((u) => <option key={u} value={u}>{u}</option>)}
              </select></label>
            <label className={styles.field}><span>Carga en texto</span>
              <input value={f.load_text} placeholder="Banda morada, 40-50-60" maxLength={60}
                onChange={(e) => set("load_text", e.target.value)} /></label>
            <label className={styles.field}><span>Descanso (seg)</span>
              <input type="number" min={0} value={f.rest_sec ?? ""} onChange={(e) => set("rest_sec", num(e.target.value))} /></label>
          </div>
        )}
        {f.kind === "tiempo" && (
          <div className={styles.grid4}>
            <label className={styles.field}><span>Duración (min)</span>
              <input type="number" min={0} step="any" value={f.duration_min ?? ""} onChange={(e) => set("duration_min", num(e.target.value))} /></label>
          </div>
        )}

        <label className={styles.field}><span>Etiquetas (separadas por coma)</span>
          <input value={tags} placeholder="prevención, fuerza excéntrica" onChange={(e) => setTags(e.target.value)} /></label>
        <label className={styles.field}><span>Indicaciones</span>
          <textarea rows={3} value={f.instructions} onChange={(e) => set("instructions", e.target.value)} /></label>
        <div className={styles.grid}>
          <label className={styles.field}><span>Material</span>
            <input value={f.equipment} onChange={(e) => set("equipment", e.target.value)} /></label>
          <label className={styles.field}><span>Video / imagen (enlace)</span>
            <input value={f.media_url} placeholder="https://…" onChange={(e) => set("media_url", e.target.value)} /></label>
          <label className={styles.field}><span>Progresión más fácil</span>
            <input value={f.easier} onChange={(e) => set("easier", e.target.value)} /></label>
          <label className={styles.field}><span>Progresión más difícil</span>
            <input value={f.harder} onChange={(e) => set("harder", e.target.value)} /></label>
        </div>
        <label className={styles.field}><span>Observaciones</span>
          <textarea rows={2} value={f.notes} onChange={(e) => set("notes", e.target.value)} /></label>
        {initial && (
          <label className={styles.check}>
            <input type="checkbox" checked={f.is_active} onChange={(e) => set("is_active", e.target.checked)} />
            Activo (desactívalo para que no aparezca al planificar; los planes anteriores lo siguen mostrando)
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

function ImportModal({ onClose, onDone }: { onClose: () => void; onDone: (msg: string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (commit: boolean) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const r = await importActivities(file, commit);
      if (commit) onDone(`Importados: ${r.create} nuevos, ${r.update} actualizados.`);
      else setPreview(r);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No se pudo leer el archivo.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open title="Importar ejercicios desde Excel" onClose={onClose} fullScreenOnMobile>
      <div className={styles.form}>
        <p className={styles.muted}>
          Usa la plantilla (botón «Plantilla Excel»). Un ejercicio con el mismo nombre que uno existente se
          actualiza; los nuevos se crean. Las filas «EJEMPLO» se ignoran. Primero verás una vista previa.
        </p>
        <input type="file" accept=".xlsx" aria-label="Archivo Excel"
          onChange={(e) => { setFile(e.target.files?.[0] ?? null); setPreview(null); }} />
        {error && <div className={styles.error} role="alert">{error}</div>}
        {preview && (
          <>
            <p>
              <strong>{preview.create}</strong> nuevos · <strong>{preview.update}</strong> a actualizar
              {preview.errors > 0 && <> · <strong className={styles.errText}>{preview.errors} con errores</strong></>}
            </p>
            <div className={styles.previewList}>
              {preview.rows.map((r) => (
                <div key={r.line} className={r.errors.length ? styles.previewErr : styles.previewRow}>
                  <span className={styles.muted}>Fila {r.line}</span> {r.name} · {r.action}
                  {r.errors.length > 0 && <span className={styles.errText}> — {r.errors.join("; ")}</span>}
                </div>
              ))}
              {preview.rows.length === 0 && <p className={styles.muted}>La planilla no tiene filas para importar.</p>}
            </div>
          </>
        )}
        <div className={styles.actions}>
          <button type="button" className={styles.secondaryBtn} onClick={onClose}>Cancelar</button>
          {!preview ? (
            <button type="button" className={styles.primaryBtn} disabled={!file || busy} onClick={() => run(false)}>
              {busy ? "Leyendo…" : "Ver vista previa"}
            </button>
          ) : (
            <button type="button" className={styles.primaryBtn}
              disabled={busy || preview.errors > 0 || preview.rows.length === 0} onClick={() => run(true)}>
              {busy ? "Importando…" : `Importar ${preview.create + preview.update}`}
            </button>
          )}
        </div>
      </div>
    </Modal>
  );
}

export default function MaestroEjerciciosPage() {
  return <Suspense fallback={null}><MaestroInner /></Suspense>;
}

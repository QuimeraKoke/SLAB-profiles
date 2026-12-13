"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { CalendarRange, Pencil, Plus, Printer, Trash2 } from "lucide-react";

import { ApiError } from "@/lib/api";
import { useBreadcrumbLabel } from "@/components/layout/Breadcrumbs";
import { useConfirm } from "@/components/ui/ConfirmDialog/ConfirmDialog";
import { useToast } from "@/components/ui/Toast/Toast";
import ItemsEditor from "@/components/kine/ItemsEditor";
import {
  type KineActivity, type KineMeta, type KineSessionFull, type ProtocolItem, type SessionBody,
  ddmm, deleteSession, fetchActivities, fetchKineMeta, fetchSession, saveSession, toItemBody,
} from "@/lib/kinePlan";
import { GpsLine } from "./GpsLine";
import styles from "./Sheet.module.css";

/** La hoja "Planificación de sesión integral": un jugador, un día, en etapas
 *  (Clínica Pre-Sesión · Gimnasio · Cancha · Clínica Post-Sesión). Cada etapa
 *  es una tarea de su área — se registra y cuenta igual que en la semana. */

const STATUS: Record<string, string> = { planned: "Planificada", done: "Realizada", partial: "Parcial", not_done: "No realizada" };

interface DraftStage {
  key: string;
  task_id?: string;
  area_id: string;
  stage: string;
  objective: string;
  items: ProtocolItem[];
  editable: boolean;
}

function stageName(meta: KineMeta | null, areaId: string, stage: string): string {
  const a = meta?.areas.find((x) => x.id === areaId)?.name ?? "Área";
  return stage === "pre" ? `${a} (Pre-Sesión)` : stage === "post" ? `${a} (Post-Sesión)` : a;
}

/** Etapas por defecto de una sesión nueva: las de U. de Chile, con las áreas
 *  que existan y el usuario planifique. */
function defaultStages(meta: KineMeta): DraftStage[] {
  const find = (n: string) => meta.areas.find((a) => a.is_active && a.name.toLowerCase() === n);
  const ok = new Set(meta.editable_area_ids);
  const plan: [string, string][] = [["clínica", "pre"], ["gimnasio", ""], ["cancha", ""], ["clínica", "post"]];
  return plan.flatMap(([n, st]) => {
    const a = find(n);
    return a && ok.has(a.id) ? [{ key: `${a.id}-${st}`, area_id: a.id, stage: st, objective: "", items: [], editable: true }] : [];
  });
}

function fmtLong(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  const t = new Date(y, m - 1, d).toLocaleDateString("es-CL", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  return t.charAt(0).toUpperCase() + t.slice(1);
}

/** Pausa como la escribe el staff: 30", 90". */
function rest(sec: number | null): string {
  return sec == null ? "" : `${sec}"`;
}

export default function SessionSheet({ id, playerId, date: initialDate }: {
  id?: string; playerId?: string; date?: string;
}) {
  const router = useRouter();
  const { toast } = useToast();
  const { confirm } = useConfirm();
  const setCrumb = useBreadcrumbLabel();
  const [meta, setMeta] = useState<KineMeta | null>(null);
  const [activities, setActivities] = useState<KineActivity[]>([]);
  const [session, setSession] = useState<KineSessionFull | null>(null);
  const [editing, setEditing] = useState(!id);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Borrador.
  const [date, setDate] = useState(initialDate ?? "");
  const [objective, setObjective] = useState("");
  const [rpe, setRpe] = useState("");
  const [criteria, setCriteria] = useState("");
  const [response, setResponse] = useState("");
  const [stages, setStages] = useState<DraftStage[]>([]);
  const [addArea, setAddArea] = useState("");
  const [addStage, setAddStage] = useState("");

  useEffect(() => {
    fetchKineMeta().then((m) => {
      setMeta(m);
      if (!id) setStages(defaultStages(m));
    }).catch((e) => setError(e instanceof ApiError ? e.message : "No se pudo cargar."));
    fetchActivities({}).then((r) => setActivities(r.activities)).catch(() => {});
  }, [id]);

  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    fetchSession(id).then((s) => { if (!cancelled) setSession(s); })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar la sesión."); });
    return () => { cancelled = true; };
  }, [id]);

  useEffect(() => {
    if (id && session) setCrumb(id, `${session.player.name} · ${ddmm(session.date)}`);
  }, [id, session, setCrumb]);

  const startEdit = (s: KineSessionFull) => {
    setDate(s.date);
    setObjective(s.objective);
    setRpe(s.target_rpe != null ? String(s.target_rpe) : "");
    setCriteria(s.progression_criteria);
    setResponse(s.post_response);
    setStages(s.stages.map((t) => ({
      key: t.id, task_id: t.id, area_id: t.area.id, stage: t.stage, objective: t.objective,
      items: t.items, editable: t.editable,
    })));
    setEditing(true);
  };

  const editableAreas = useMemo(
    () => (meta?.areas ?? []).filter((a) => a.is_active && meta!.editable_area_ids.includes(a.id)),
    [meta],
  );

  const save = async () => {
    setError(null);
    const pid = session?.player_id ?? playerId;
    if (!pid || !date) { setError("Falta el jugador o la fecha."); return; }
    const r = rpe === "" ? null : Number(rpe);
    if (r != null && (Number.isNaN(r) || r < 0 || r > 10)) { setError("El RPE objetivo va de 0 a 10."); return; }
    const empty = stages.find((s) => s.editable && s.items.length === 0);
    if (empty) { setError(`${stageName(meta, empty.area_id, empty.stage)}: agrega al menos un ejercicio o quita la etapa.`); return; }
    if (stages.length === 0) { setError("Agrega al menos una etapa."); return; }
    const body: SessionBody = {
      player_id: pid, date, objective, target_rpe: r, progression_criteria: criteria, post_response: response,
      stages: stages.map((s) => ({ area_id: s.area_id, stage: s.stage, objective: s.objective, items: s.items.map(toItemBody) })),
    };
    setSaving(true);
    try {
      const out = await saveSession(body, id);
      toast.success(id ? "Sesión guardada." : "Sesión creada.");
      if (!id) {
        router.replace(`/planificacion-kine/sesion/${out.id}`);
        return;
      }
      setSession(out);
      setEditing(false);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No se pudo guardar.");
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!session) return;
    const ok = await confirm({
      title: "Eliminar sesión", variant: "danger", confirmLabel: "Eliminar",
      message: `Se elimina la sesión de ${session.player.name} del ${ddmm(session.date)} con todas sus etapas, incluido lo registrado como realizado.`,
    });
    if (!ok) return;
    try {
      await deleteSession(session.id);
      toast.success("Sesión eliminada.");
      router.replace(`/planificacion-kine?jugador=${session.player_id}&jsem=${session.date}`);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "No se pudo eliminar.");
    }
  };

  const addNewStage = () => {
    if (!addArea) return;
    const key = `${addArea}-${addStage}`;
    if (stages.some((s) => `${s.area_id}-${s.stage}` === key)) {
      setError("Esa etapa ya está en la sesión.");
      return;
    }
    const order = (s: DraftStage) => (s.stage === "pre" ? 0 : s.stage === "post" ? 2 : 1);
    const next = [...stages, { key, area_id: addArea, stage: addStage, objective: "", items: [], editable: true }];
    setStages(next.sort((a, b) => order(a) - order(b)));
    setAddArea("");
    setAddStage("");
  };

  if (error && !meta) return <div className={styles.page}><div className={styles.error} role="alert">{error}</div></div>;
  if (!meta || (id && !session)) return <div className={styles.page}><p className={styles.muted}>Cargando…</p></div>;

  // ── edición ──────────────────────────────────────────────────────────────
  if (editing) {
    return (
      <div className={styles.page}>
        <header className={styles.toolbar}>
          <h1 className={styles.h1}>{id ? "Editar sesión" : "Nueva sesión"}{session ? ` · ${session.player.name}` : ""}</h1>
        </header>
        {error && <div className={styles.error} role="alert">{error}</div>}
        <section className={styles.card}>
          <div className={styles.formGrid}>
            <label className={styles.field}><span>Fecha</span>
              <input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
            <label className={styles.field}><span>RPE objetivo (0–10)</span>
              <input type="number" min={0} max={10} inputMode="numeric" value={rpe} onChange={(e) => setRpe(e.target.value)} /></label>
            <label className={`${styles.field} ${styles.span2}`}><span>Objetivo principal</span>
              <input value={objective} maxLength={300} placeholder="Fuerza unilateral" onChange={(e) => setObjective(e.target.value)} /></label>
          </div>
        </section>

        {stages.map((s, i) => (
          <section key={s.key} className={styles.card}>
            <header className={styles.stageHead}>
              <span className={styles.stageNum}>{i + 1}</span>
              <h2 className={styles.h2}>{stageName(meta, s.area_id, s.stage)}</h2>
              {s.editable ? (
                <button type="button" className={styles.iconBtn} aria-label={`Quitar ${stageName(meta, s.area_id, s.stage)}`}
                  onClick={() => setStages(stages.filter((x) => x.key !== s.key))}><Trash2 size={15} /></button>
              ) : <span className={styles.muted}>Solo lectura: otra área</span>}
            </header>
            {s.editable ? (
              <>
                <label className={styles.field}><span>Objetivo de la etapa (opcional)</span>
                  <input value={s.objective} maxLength={300}
                    onChange={(e) => setStages(stages.map((x) => (x.key === s.key ? { ...x, objective: e.target.value } : x)))} /></label>
                <ItemsEditor items={s.items} activities={activities} areaId={s.area_id} loadUnits={meta.load_units} categories={meta.categories}
                  pickId={`pick-${s.key}`}
                  onChange={(items) => setStages(stages.map((x) => (x.key === s.key ? { ...x, items } : x)))} />
              </>
            ) : (
              <ol className={styles.plainList}>{s.items.map((it, k) => <li key={k}>{it.activity_name}</li>)}</ol>
            )}
          </section>
        ))}

        <section className={styles.card}>
          <div className={styles.addStage}>
            <label className={styles.field}><span>Agregar etapa</span>
              <select value={addArea} onChange={(e) => setAddArea(e.target.value)}>
                <option value="">— Área —</option>
                {editableAreas.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </select></label>
            <label className={styles.field}><span>Momento</span>
              <select value={addStage} onChange={(e) => setAddStage(e.target.value)}>
                <option value="">Durante la sesión</option>
                <option value="pre">Pre-Sesión</option>
                <option value="post">Post-Sesión</option>
              </select></label>
            <button type="button" className={styles.secondaryBtn} disabled={!addArea} onClick={addNewStage}>
              <Plus size={15} aria-hidden="true" /> Agregar
            </button>
          </div>
        </section>

        <section className={styles.card}>
          <div className={styles.formGrid}>
            <label className={`${styles.field} ${styles.span2}`}><span>Criterios de progresión / alertas clínicas</span>
              <textarea rows={3} value={criteria} onChange={(e) => setCriteria(e.target.value)} /></label>
            <label className={`${styles.field} ${styles.span2}`}><span>Respuesta post-sesión / comentarios finales</span>
              <textarea rows={3} value={response} onChange={(e) => setResponse(e.target.value)} /></label>
          </div>
        </section>

        <div className={styles.actions}>
          <button type="button" className={styles.secondaryBtn}
            onClick={() => (id ? setEditing(false) : router.back())}>Cancelar</button>
          <button type="button" className={styles.primaryBtn} disabled={saving} onClick={save}>
            {saving ? "Guardando…" : "Guardar sesión"}
          </button>
        </div>
      </div>
    );
  }

  // ── hoja ─────────────────────────────────────────────────────────────────
  const s = session!;
  const injury = s.injuries.find((x) => x.episode_id === s.injury_day?.episode_id) ?? s.injuries[s.injuries.length - 1];
  return (
    <div className={styles.page}>
      <div className={`${styles.toolbar} ${styles.noPrint}`}>
        <Link href={`/planificacion-kine?jugador=${s.player_id}&jsem=${s.date}`} className={styles.link}>Semana de {s.player.name} →</Link>
        <span className={styles.spacer} />
        <button type="button" className={styles.secondaryBtn} onClick={() => window.print()}>
          <Printer size={15} aria-hidden="true" /> Descargar PDF
        </button>
        {s.can_edit && (
          <>
            <button type="button" className={styles.dangerBtn} onClick={remove}><Trash2 size={15} aria-hidden="true" /> Eliminar</button>
            <button type="button" className={styles.primaryBtn} onClick={() => startEdit(s)}><Pencil size={15} aria-hidden="true" /> Editar</button>
          </>
        )}
      </div>

      <article className={styles.sheet}>
        <header className={styles.sheetHead}>
          <div>
            <p className={styles.kicker}>Planificación de sesión integral</p>
            <h1 className={styles.sheetTitle}>{s.player.name}</h1>
            <p className={styles.sub}>{fmtLong(s.date)}</p>
          </div>
          {s.cycle && (
            <Link href={`/planificacion-kine/microciclo/${s.cycle.id}`} className={styles.badge}>
              <CalendarRange size={14} aria-hidden="true" /> Sesión {s.cycle.number_in_cycle} · {s.cycle.title || `Microciclo ${ddmm(s.cycle.start_date)}–${ddmm(s.cycle.end_date)}`}
            </Link>
          )}
        </header>

        <dl className={styles.facts}>
          <div><dt>Diagnóstico</dt><dd>{injury ? injury.title : "—"}{s.injury_day ? ` · Día ${s.injury_day.day} (Sem. ${s.injury_day.week})` : ""}</dd></div>
          <div><dt>Objetivo principal</dt><dd>{s.objective || "—"}</dd></div>
          <div><dt>RPE objetivo</dt><dd>{s.target_rpe ?? "—"}</dd></div>
          {s.cycle?.day && (
            <div><dt>Día del microciclo</dt><dd>{[s.cycle.day.label, s.cycle.day.load_label].filter(Boolean).join(" · ") || "—"}</dd></div>
          )}
        </dl>

        <ul className={styles.stageChips}>
          {s.stages.map((t, i) => (
            <li key={t.id} style={{ borderLeftColor: t.area.color }}>
              <span className={styles.muted}>Etapa {i + 1}</span> <strong>{t.stage_label}</strong> · {t.items.length} ejerc.
            </li>
          ))}
        </ul>

        {s.stages.map((t, i) => (
          <section key={t.id} className={styles.stage}>
            <header className={styles.stageHead}>
              <span className={styles.stageNum} style={{ background: t.area.color }}>{i + 1}</span>
              <h2 className={styles.h2}>{t.stage_label}</h2>
              <span className={styles.status} data-status={t.status}>{STATUS[t.status]}{t.progress != null ? ` · ${Math.round(t.progress * 100)} %` : ""}</span>
            </header>
            {t.objective && <p className={styles.stageObj}>{t.objective}</p>}
            <div className={styles.tableWrap}>
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th scope="col">#</th><th scope="col">Ejercicio / intervención</th><th scope="col">Series</th>
                    <th scope="col">Reps / tiempo / dist.</th><th scope="col">Carga / intensidad</th>
                    <th scope="col">Pausa</th><th scope="col">Indicaciones</th>
                  </tr>
                </thead>
                <tbody>
                  {t.items.map((it, k) => (
                    <tr key={it.id ?? k}>
                      <td className={styles.num}>{k + 1}</td>
                      <td><strong>{it.block ? `${it.block} ` : ""}{it.activity_name}</strong></td>
                      <td>{it.sets ?? ""}</td>
                      <td>{it.duration_min != null ? `${it.duration_min} min` : it.reps}</td>
                      <td>{it.load_text || (it.load != null ? `${it.load} ${it.load_unit}`.trim() : "")}</td>
                      <td>{rest(it.rest_sec)}</td>
                      <td>{it.instructions}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {t.comment && <p className={styles.muted}>Comentario: {t.comment}</p>}
          </section>
        ))}

        <div className={styles.twoCol}>
          <section className={styles.note}><h3>Criterios de progresión / alertas clínicas</h3><p>{s.progression_criteria || "—"}</p></section>
          <section className={styles.note}><h3>Respuesta post-sesión / comentarios finales</h3><p>{s.post_response || "—"}</p></section>
        </div>

        {s.gps && (
          <section className={styles.note}>
            <h3>GPS del día</h3>
            <GpsLine g={s.gps} />
          </section>
        )}
        {s.created_by && <p className={styles.footnote}>Planificada por {s.created_by}</p>}
      </article>
    </div>
  );
}

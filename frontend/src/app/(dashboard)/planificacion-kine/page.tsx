"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ChevronLeft, ChevronRight, Copy, Dumbbell, Layers, Plus } from "lucide-react";

import { ApiError } from "@/lib/api";
import { useCategoryContext } from "@/context/CategoryContext";
import Modal from "@/components/ui/Modal/Modal";
import { useConfirm } from "@/components/ui/ConfirmDialog/ConfirmDialog";
import { useToast } from "@/components/ui/Toast/Toast";
import RecordCard from "@/components/kine/RecordCard";
import TaskModal from "@/components/kine/TaskModal";
import ComplianceView from "@/components/kine/ComplianceView";
import PlayerFlags from "@/components/kine/PlayerFlags";
import {
  type KineActivity,
  type KineMeta,
  type KineProtocol,
  type KineTask,
  type KineWeekData,
  type TaskStatus,
  copyWeek,
  createTasks,
  fetchDay,
  fetchActivities,
  fetchKineMeta,
  fetchProtocols,
  fetchWeek,
} from "@/lib/kinePlan";
import styles from "./page.module.css";

/** Planificación kinésica › Semana (PLAN_PLANIFICACION_KINE.md §7.1).
 *  Jugadores × 7 días (con su etiqueta MD y el partido); cada celda, las
 *  tareas de ese jugador ese día. URL: ?semana=&area=&solo=&dia=. */

const DOW = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];
const STATUS: Record<TaskStatus, { icon: string; label: string }> = {
  planned: { icon: "○", label: "Planificada" },
  done: { icon: "●", label: "Realizada" },
  partial: { icon: "◐", label: "Parcial" },
  not_done: { icon: "✕", label: "No realizada" },
};

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
function parse(s: string): Date {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
}
function addDays(s: string, n: number): string {
  const d = parse(s);
  d.setDate(d.getDate() + n);
  return iso(d);
}
function fmtDay(s: string): string {
  return parse(s).toLocaleDateString("es-CL", { day: "numeric", month: "short" });
}

function taskLabel(t: KineTask): string {
  const first = t.protocol?.name ?? t.items[0]?.activity_name ?? "Tarea";
  const extra = t.protocol ? 0 : t.items.length - 1;
  return extra > 0 ? `${first} +${extra}` : first;
}

type Editing =
  | { mode: "new"; playerId: string; date: string }
  | { mode: "edit"; task: KineTask };

function SemanaInner() {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const { toast } = useToast();
  const { confirm } = useConfirm();
  const { categoryId, categories, loading: catLoading } = useCategoryContext();
  const semana = sp.get("semana") ?? "";
  const areaFilter = sp.get("area") ?? "";
  const soloConTareas = sp.get("solo") === "1";
  const soloAlertas = sp.get("alertas") === "1";
  const vista = sp.get("vista") === "hoy" ? "hoy" : sp.get("vista") === "cumplimiento" ? "cumplimiento" : "semana";

  const setUrl = useCallback((patch: Record<string, string>) => {
    const qs = new URLSearchParams(sp.toString());
    for (const [k, v] of Object.entries(patch)) { if (v) qs.set(k, v); else qs.delete(k); }
    router.replace(`${pathname}?${qs}`, { scroll: false });
  }, [sp, router, pathname]);

  const [meta, setMeta] = useState<KineMeta | null>(null);
  const [activities, setActivities] = useState<KineActivity[]>([]);
  const [protocols, setProtocols] = useState<KineProtocol[]>([]);
  const [week, setWeek] = useState<KineWeekData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [applyOpen, setApplyOpen] = useState(false);
  const [query, setQuery] = useState("");

  useEffect(() => {
    fetchKineMeta().then(setMeta).catch((e) => setError(e instanceof ApiError ? e.message : "No se pudo cargar."));
    fetchActivities({}).then((r) => setActivities(r.activities)).catch(() => {});
    fetchProtocols().then((r) => setProtocols(r.protocols)).catch(() => {});
  }, []);

  useEffect(() => {
    if (!categoryId) return;
    let cancelled = false;
    fetchWeek(categoryId, semana)
      .then((w) => { if (!cancelled) { setWeek(w); setError(null); } })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar la semana."); });
    return () => { cancelled = true; };
  }, [categoryId, semana, reload]);

  const editable = useMemo(() => new Set(week?.editable_area_ids ?? []), [week]);
  const today = week?.days.find((d) => d.is_today)?.date;
  const dia = sp.get("dia") || today || week?.days[0]?.date || "";

  const tasksBy = useMemo(() => {
    const m = new Map<string, KineTask[]>();
    for (const t of week?.tasks ?? []) {
      if (areaFilter && t.area.id !== areaFilter) continue;
      const k = `${t.player_id}|${t.date}`;
      m.set(k, [...(m.get(k) ?? []), t]);
    }
    return m;
  }, [week, areaFilter]);

  const players = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (week?.players ?? []).filter((p) => {
      if (q && !p.name.toLowerCase().includes(q)) return false;
      if (soloAlertas) {
        const f = week!.flags[p.id];
        if (!f || (!f.alerts && !f.status)) return false;
      }
      if (!soloConTareas) return true;
      return week!.days.some((d) => tasksBy.has(`${p.id}|${d.date}`));
    });
  }, [week, query, soloConTareas, soloAlertas, tasksBy]);

  const canPlan = editable.size > 0;
  const categoryName = categories.find((c) => c.id === categoryId)?.name ?? "";

  const onCopy = async () => {
    if (!week || !categoryId) return;
    const prev = addDays(week.start, -7);
    const ok = await confirm({
      title: "Copiar semana anterior",
      message: `Se copian a esta semana las tareas de la semana del ${fmtDay(prev)} (sin lo realizado), solo de las áreas que planificas. Lo que ya esté igual en esta semana no se duplica.`,
      confirmLabel: "Copiar",
    });
    if (!ok) return;
    try {
      const r = await copyWeek(categoryId, prev, week.start);
      toast.success(r.created ? `Copiadas ${r.created} tareas${r.skipped ? ` (${r.skipped} ya estaban)` : ""}.` : "No había tareas nuevas que copiar.");
      setReload((n) => n + 1);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "No se pudo copiar.");
    }
  };

  if (catLoading) return <div className={styles.page}><p className={styles.muted}>Cargando…</p></div>;
  if (!categoryId) return <div className={styles.page}><p className={styles.muted}>Elige una categoría arriba.</p></div>;

  const renderCell = (playerId: string, date: string) => {
    const list = tasksBy.get(`${playerId}|${date}`) ?? [];
    return (
      <div className={styles.cell}>
        {list.map((t) => {
          const can = editable.has(t.area.id);
          const st = STATUS[t.status];
          return (
            <button key={t.id} type="button" className={styles.chip} style={{ borderLeftColor: t.area.color }}
              onClick={() => setEditing({ mode: "edit", task: t })}
              title={`${t.area.name} · ${taskLabel(t)} · ${st.label}${t.progress != null ? ` (${Math.round(t.progress * 100)} %)` : ""}${can ? "" : " · solo lectura"}`}>
              <span className={styles.chipStatus} aria-label={st.label}>{st.icon}</span>
              <span className={styles.chipText}>{taskLabel(t)}</span>
            </button>
          );
        })}
        {canPlan && (
          <button type="button" className={styles.addCell} onClick={() => setEditing({ mode: "new", playerId, date })}
            aria-label={`Agregar tarea el ${fmtDay(date)}`}>
            <Plus size={13} aria-hidden="true" />
          </button>
        )}
      </div>
    );
  };

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <div>
          <h1 className={styles.h1}><Dumbbell size={20} aria-hidden="true" /> Planificación kinésica</h1>
          <p className={styles.sub}>{categoryName} · cada área planifica lo suyo para la semana.</p>
        </div>
        {canPlan && vista === "semana" && (
          <div className={styles.headerActions}>
            <button type="button" className={styles.secondaryBtn} onClick={onCopy}>
              <Copy size={15} aria-hidden="true" /> Copiar semana anterior
            </button>
            <button type="button" className={styles.primaryBtn} onClick={() => setApplyOpen(true)}>
              <Layers size={15} aria-hidden="true" /> Aplicar protocolo
            </button>
          </div>
        )}
      </header>

      <div className={styles.viewTabs} role="tablist" aria-label="Vista">
        <button type="button" role="tab" aria-selected={vista === "semana"}
          className={vista === "semana" ? styles.viewOn : styles.view} onClick={() => setUrl({ vista: "" })}>Semana</button>
        <button type="button" role="tab" aria-selected={vista === "hoy"}
          className={vista === "hoy" ? styles.viewOn : styles.view} onClick={() => setUrl({ vista: "hoy" })}>Registrar el día</button>
        <button type="button" role="tab" aria-selected={vista === "cumplimiento"}
          className={vista === "cumplimiento" ? styles.viewOn : styles.view} onClick={() => setUrl({ vista: "cumplimiento" })}>Cumplimiento</button>
      </div>

      {vista === "cumplimiento" ? (
        <ComplianceView categoryId={categoryId} desde={sp.get("desde") ?? ""} hasta={sp.get("hasta") ?? ""}
          area={areaFilter} onRange={(d, h) => setUrl({ desde: d, hasta: h })}
          areas={(meta?.areas ?? []).filter((a) => a.is_active)} onArea={(id) => setUrl({ area: id })} />
      ) : vista === "hoy" ? (
        <DayView categoryId={categoryId} date={sp.get("fecha") ?? ""} areaFilter={areaFilter}
          onDate={(d) => setUrl({ fecha: d })} />
      ) : (
      <>
      <div className={styles.toolbar}>
        <div className={styles.weekNav}>
          <button type="button" aria-label="Semana anterior" onClick={() => week && setUrl({ semana: addDays(week.start, -7), dia: "" })}>
            <ChevronLeft size={16} />
          </button>
          <span className={styles.weekLabel}>
            {week ? `Semana del ${fmtDay(week.start)} al ${fmtDay(addDays(week.start, 6))}` : "…"}
          </span>
          <button type="button" aria-label="Semana siguiente" onClick={() => week && setUrl({ semana: addDays(week.start, 7), dia: "" })}>
            <ChevronRight size={16} />
          </button>
          {semana && <button type="button" className={styles.todayBtn} onClick={() => setUrl({ semana: "", dia: "" })}>Hoy</button>}
        </div>
        <select aria-label="Área" value={areaFilter} onChange={(e) => setUrl({ area: e.target.value })}>
          <option value="">Todas las áreas</option>
          {meta?.areas.filter((a) => a.is_active).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select>
        <input type="search" className={styles.search} placeholder="Buscar jugador…" aria-label="Buscar jugador"
          value={query} onChange={(e) => setQuery(e.target.value)} />
        <label className={styles.check}>
          <input type="checkbox" checked={soloConTareas} onChange={(e) => setUrl({ solo: e.target.checked ? "1" : "" })} />
          Solo con tareas
        </label>
        <label className={styles.check}>
          <input type="checkbox" checked={soloAlertas} onChange={(e) => setUrl({ alertas: e.target.checked ? "1" : "" })} />
          Solo con alertas o lesión
        </label>
      </div>

      {meta && (
        <div className={styles.legend}>
          {meta.areas.filter((a) => a.is_active).map((a) => (
            <span key={a.id} className={styles.legendItem}><span className={styles.dot} style={{ background: a.color }} />{a.name}</span>
          ))}
          <span className={styles.legendItem}>○ planificada · ● realizada · ◐ parcial · ✕ no realizada</span>
        </div>
      )}

      {error && <div className={styles.error} role="alert">{error}</div>}
      {/* Por qué no se puede planificar — sin esto la pantalla simplemente no
          mostraba los "+" ni los botones, sin decir nada. */}
      {meta && week && !canPlan && (
        <div className={styles.notice} role="status">
          {meta.areas.filter((a) => a.is_active).length === 0 ? (
            meta.can_coordinate
              ? <>Este club todavía no tiene áreas kinésicas. Créalas en{" "}
                  <Link href="/configuraciones/areas-kine">Configuración kinésica › Áreas y responsables</Link>.</>
              : "Este club todavía no tiene áreas kinésicas. Pídele a la coordinación kinésica que las configure."
          ) : (
            "Solo lectura: no eres responsable de ningún área kinésica. La coordinación te puede asignar una en Configuración kinésica › Áreas y responsables."
          )}
        </div>
      )}
      {meta && week && canPlan && activities.length === 0 && (
        <div className={styles.notice} role="status">
          El maestro de ejercicios está vacío: para planificar, primero agrega ejercicios en{" "}
          {meta.can_coordinate
            ? <Link href="/configuraciones/ejercicios">Configuración kinésica › Ejercicios</Link>
            : "Configuración kinésica › Ejercicios (lo hace la coordinación)"}.
        </div>
      )}
      {!week ? <p className={styles.muted}>Cargando semana…</p> : (
        <>
          {/* Escritorio: la grilla completa. */}
          <div className={styles.gridWrap}>
            <table className={styles.grid}>
              <thead>
                <tr>
                  <th scope="col" className={styles.playerCol}>Jugador</th>
                  {week.days.map((d, i) => (
                    <th key={d.date} scope="col" className={d.is_today ? styles.todayCol : undefined}>
                      <div className={styles.dayHead}>
                        <span>{DOW[i]} {fmtDay(d.date)}</span>
                        {d.md && <span className={d.md === "MD" ? styles.mdMatch : styles.md}>{d.md}</span>}
                      </div>
                      {d.match && <div className={styles.match} title={d.match}>{d.match}</div>}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {players.map((p) => (
                  <tr key={p.id}>
                    <th scope="row" className={styles.playerCol}>
                      <span className={styles.playerName}>{p.name}</span>
                      {p.position && <span className={styles.playerPos}>{p.position}</span>}
                      <PlayerFlags flag={week.flags[p.id]} playerId={p.id} />
                    </th>
                    {week.days.map((d) => (
                      <td key={d.date} className={d.is_today ? styles.todayCol : undefined}>{renderCell(p.id, d.date)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Celular: un día a la vez. */}
          <div className={styles.mobile}>
            <div className={styles.dayTabs} role="tablist" aria-label="Día">
              {week.days.map((d, i) => (
                <button key={d.date} type="button" role="tab" aria-selected={dia === d.date}
                  className={dia === d.date ? styles.dayTabOn : styles.dayTab} onClick={() => setUrl({ dia: d.date })}>
                  <span>{DOW[i]}</span>
                  <span className={styles.dayTabNum}>{parse(d.date).getDate()}</span>
                  {d.md && <span className={d.md === "MD" ? styles.mdMatch : styles.md}>{d.md}</span>}
                </button>
              ))}
            </div>
            {week.days.find((d) => d.date === dia)?.match && (
              <p className={styles.match}>{week.days.find((d) => d.date === dia)?.match}</p>
            )}
            <ul className={styles.cards}>
              {players.map((p) => (
                <li key={p.id} className={styles.card}>
                  <div className={styles.cardHead}>
                    <span className={styles.playerName}>{p.name}</span>
                    {p.position && <span className={styles.playerPos}>{p.position}</span>}
                  </div>
                  <PlayerFlags flag={week.flags[p.id]} playerId={p.id} detail />
                  {renderCell(p.id, dia)}
                </li>
              ))}
            </ul>
          </div>
          {players.length === 0 && (
            <p className={styles.muted}>{soloConTareas ? "Nadie tiene tareas esta semana con estos filtros." : "Ningún jugador coincide."}</p>
          )}
        </>
      )}

      </>
      )}

      {editing && week && meta && (
        <TaskModal
          categoryId={week.category.id}
          task={editing.mode === "edit" ? editing.task : null}
          playerId={editing.mode === "edit" ? editing.task.player_id : editing.playerId}
          date={editing.mode === "edit" ? editing.task.date : editing.date}
          dayLabel={week.days.find((d) => d.date === (editing.mode === "edit" ? editing.task.date : editing.date))?.md}
          players={week.players}
          flags={week.flags}
          meta={meta}
          activities={activities}
          protocols={protocols}
          editable={editable}
          onClose={() => setEditing(null)}
          onSaved={(msg) => { toast.success(msg); setEditing(null); setReload((n) => n + 1); }}
          confirm={confirm}
        />
      )}
      {applyOpen && week && meta && categoryId && (
        <ApplyModal
          week={week}
          protocols={protocols.filter((p) => editable.has(p.area.id))}
          categoryId={categoryId}
          defaultDay={dia}
          onClose={() => setApplyOpen(false)}
          onSaved={(msg) => { toast.success(msg); setApplyOpen(false); setReload((n) => n + 1); }}
        />
      )}
    </div>
  );
}

function ApplyModal({ week, protocols, categoryId, defaultDay, onClose, onSaved }: {
  week: KineWeekData; protocols: KineProtocol[]; categoryId: string; defaultDay: string;
  onClose: () => void; onSaved: (msg: string) => void;
}) {
  const [protocolId, setProtocolId] = useState(protocols[0]?.id ?? "");
  const [days, setDays] = useState<Set<string>>(new Set(defaultDay ? [defaultDay] : []));
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [objective, setObjective] = useState("");
  const [q, setQ] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const proto = protocols.find((p) => p.id === protocolId);
  const shown = week.players.filter((p) => p.name.toLowerCase().includes(q.trim().toLowerCase()));
  const toggle = (set: Set<string>, setter: (s: Set<string>) => void, id: string) => {
    const n = new Set(set);
    if (n.has(id)) n.delete(id); else n.add(id);
    setter(n);
  };

  const submit = async () => {
    if (!proto || picked.size === 0 || days.size === 0) return;
    setSaving(true);
    setError(null);
    try {
      const r = await createTasks({
        category_id: categoryId, player_ids: [...picked], dates: [...days], area_id: proto.area.id,
        objective: objective || proto.objective, protocol_id: proto.id, items: [],
      });
      onSaved(`Protocolo aplicado: ${r.created} tareas.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo aplicar.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal open title="Aplicar protocolo a varios jugadores" onClose={onClose} fullScreenOnMobile>
      <div className={styles.form}>
        {protocols.length === 0 ? (
          <p className={styles.muted}>No hay protocolos de tus áreas. Créalos en Administración › Configuración kinésica › Protocolos.</p>
        ) : (
          <>
            {error && <div className={styles.error} role="alert">{error}</div>}
            <label className={styles.field}><span>Protocolo</span>
              <select value={protocolId} onChange={(e) => setProtocolId(e.target.value)}>
                {protocols.map((p) => <option key={p.id} value={p.id}>{p.name} · {p.area.name}</option>)}
              </select></label>
            {proto && (
              <p className={styles.muted}>{proto.items.map((it) => it.activity_name).join(" · ")}{proto.when ? ` — ${proto.when}` : ""}</p>
            )}
            <fieldset className={styles.daysPick}>
              <legend>Días</legend>
              {week.days.map((d, i) => (
                <label key={d.date} className={days.has(d.date) ? styles.dayOn : styles.dayOpt}>
                  <input type="checkbox" checked={days.has(d.date)} onChange={() => toggle(days, setDays, d.date)} />
                  {DOW[i]} {parse(d.date).getDate()}{d.md ? ` · ${d.md}` : ""}
                </label>
              ))}
            </fieldset>
            <fieldset className={styles.playersPick}>
              <legend>Jugadores ({picked.size})</legend>
              <div className={styles.pickTools}>
                <input type="search" className={styles.search} placeholder="Buscar…" aria-label="Buscar jugador" value={q} onChange={(e) => setQ(e.target.value)} />
                <button type="button" className={styles.linkBtn} onClick={() => setPicked(new Set(shown.map((p) => p.id)))}>Todos</button>
                <button type="button" className={styles.linkBtn} onClick={() => setPicked(new Set())}>Ninguno</button>
              </div>
              <div className={styles.playersList}>
                {shown.map((p) => (
                  <label key={p.id} className={styles.person}>
                    <input type="checkbox" checked={picked.has(p.id)} onChange={() => toggle(picked, setPicked, p.id)} />
                    {p.name}
                  </label>
                ))}
              </div>
            </fieldset>
            <label className={styles.field}><span>Objetivo (opcional)</span>
              <input value={objective} placeholder={proto?.objective || ""} onChange={(e) => setObjective(e.target.value)} /></label>
            <p className={styles.muted}>Cada jugador queda con su propia copia del protocolo: después se ajusta uno sin tocar a los demás.</p>
          </>
        )}
        <div className={styles.actions}>
          <span className={styles.spacer} />
          <button type="button" className={styles.secondaryBtn} onClick={onClose}>Cancelar</button>
          <button type="button" className={styles.primaryBtn} disabled={saving || !proto || picked.size === 0 || days.size === 0} onClick={submit}>
            {saving ? "Aplicando…" : `Aplicar (${picked.size * days.size} tareas)`}
          </button>
        </div>
      </div>
    </Modal>
  );
}

/** "Registrar el día": las tareas de un día en MIS áreas, una tarjeta por
 *  tarea, para marcar en el gimnasio o la camilla desde el celular. */
function DayView({ categoryId, date, areaFilter, onDate }: {
  categoryId: string; date: string; areaFilter: string; onDate: (d: string) => void;
}) {
  const { toast } = useToast();
  const [data, setData] = useState<Awaited<ReturnType<typeof fetchDay>> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchDay(categoryId, date)
      .then((d) => { if (!cancelled) { setData(d); setError(null); } })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar el día."); });
    return () => { cancelled = true; };
  }, [categoryId, date]);

  const day = data?.date ?? date;
  const tasks = (data?.tasks ?? []).filter((t) => !areaFilter || t.area.id === areaFilter);
  const pending = tasks.filter((t) => t.status === "planned").length;

  return (
    <div className={styles.dayView}>
      <div className={styles.weekNav}>
        <button type="button" aria-label="Día anterior" onClick={() => day && onDate(addDays(day, -1))}><ChevronLeft size={16} /></button>
        <span className={styles.weekLabel}>
          {day ? parse(day).toLocaleDateString("es-CL", { weekday: "long", day: "numeric", month: "long" }) : "…"}
        </span>
        <button type="button" aria-label="Día siguiente" onClick={() => day && onDate(addDays(day, 1))}><ChevronRight size={16} /></button>
        {date && <button type="button" className={styles.todayBtn} onClick={() => onDate("")}>Hoy</button>}
      </div>
      {error && <div className={styles.error} role="alert">{error}</div>}
      {!data ? <p className={styles.muted}>Cargando…</p> : tasks.length === 0 ? (
        <p className={styles.muted}>No tienes tareas planificadas para este día.</p>
      ) : (
        <>
          <p className={styles.muted}>{tasks.length} tareas · {pending} sin registrar</p>
          <div className={styles.recordList}>
            {tasks.map((t) => (
              <RecordCard key={`${t.id}-${t.status}-${t.progress}`} task={t} reasons={data.reasons} playerName={t.player_name}
                flags={<PlayerFlags flag={data.flags[t.player_id]} playerId={t.player_id} detail />}
                onChange={(nt, msg) => {
                  toast.success(msg);
                  setData((d) => d && { ...d, tasks: d.tasks.map((x) => (x.id === nt.id ? { ...nt, player_name: x.player_name } : x)) });
                }} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}

export default function PlanificacionKinePage() {
  return <Suspense fallback={null}><SemanaInner /></Suspense>;
}

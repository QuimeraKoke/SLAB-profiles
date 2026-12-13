"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ChevronLeft, ChevronRight, Copy, Dumbbell, Layers, Plus, Printer } from "lucide-react";

import { ApiError } from "@/lib/api";
import { useCategoryContext } from "@/context/CategoryContext";
import Modal from "@/components/ui/Modal/Modal";
import { useConfirm } from "@/components/ui/ConfirmDialog/ConfirmDialog";
import { useToast } from "@/components/ui/Toast/Toast";
import RecordCard from "@/components/kine/RecordCard";
import TaskModal from "@/components/kine/TaskModal";
import ComplianceView from "@/components/kine/ComplianceView";
import PlayerFlags from "@/components/kine/PlayerFlags";
import PlayerWeekModal from "@/components/kine/PlayerWeekModal";
import { DayPauta, WeekSheet, stageGroups } from "@/components/kine/WeekPrint";
import CycleForm from "@/components/kine/CycleForm";
import {
  type KineActivity,
  type KineCycleFull,
  type KineMeta,
  type KineProtocol,
  type KineTask,
  type KineWeekData,
  type TaskStatus,
  LOAD_COLORS,
  copyWeek,
  createTasks,
  fetchCycle,
  fetchDay,
  fetchActivities,
  fetchKineMeta,
  fetchProtocols,
  fetchWeek,
  saveWeekObjective,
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
  // Objetivo de la semana de la categoría (encabezado) y plan de la semana de
  // un jugador (su microciclo) en edición.
  const [teamObjOpen, setTeamObjOpen] = useState(false);
  const [planEditing, setPlanEditing] = useState<{ playerId: string; cycleId: string | null } | null>(null);
  // «Descargar PDF»: qué documento se imprime (la semana o la pauta de un día).
  const [printing, setPrinting] = useState<
    { kind: "week" } | { kind: "day"; date: string; week?: KineWeekData; tasks?: KineTask[]; title?: string } | null
  >(null);
  useEffect(() => {
    if (!printing) return;
    const done = () => setPrinting(null);
    window.addEventListener("afterprint", done);
    const t = setTimeout(() => window.print(), 50);
    return () => { clearTimeout(t); window.removeEventListener("afterprint", done); };
  }, [printing]);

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

  // Clic en el nombre de un jugador → su semana (modal). En la URL: jugador y
  // jsem (la semana del modal, que se mueve sola sin tocar la grilla).
  const jugador = sp.get("jugador") ?? "";
  const playerModal = jugador ? (
    <PlayerWeekModal playerId={jugador} start={sp.get("jsem") ?? ""}
      onWeek={(w) => setUrl({ jsem: w })} onClose={() => setUrl({ jugador: "", jsem: "" })} />
  ) : null;
  const openPlayer = (id: string) => setUrl({ jugador: id, jsem: week?.start ?? "" });

  if (catLoading) return <div className={styles.page}><p className={styles.muted}>Cargando…</p>{playerModal}</div>;
  if (!categoryId) return <div className={styles.page}><p className={styles.muted}>Elige una categoría arriba.</p>{playerModal}</div>;

  const dayTasks = (date: string) =>
    players.flatMap((p) => tasksBy.get(`${p.id}|${date}`) ?? []);
  const printDay = (date: string) => setPrinting({ kind: "day", date });

  // Celda «Plan semana»: el objetivo del microciclo del jugador (tooltip =
  // detalle). Clic → el modal con todo el plan de la semana.
  const renderPlan = (playerId: string) => {
    const c = week?.cycles[playerId];
    if (!c) {
      return canPlan ? (
        <button type="button" className={styles.objAdd} onClick={() => setPlanEditing({ playerId, cycleId: null })}
          aria-label="Agregar plan de la semana"><Plus size={12} aria-hidden="true" /> Plan</button>
      ) : <span className={styles.muted}>—</span>;
    }
    const head = [c.title || "Plan de la semana", `${c.start_date.slice(8, 10)}/${c.start_date.slice(5, 7)}–${c.end_date.slice(8, 10)}/${c.end_date.slice(5, 7)}`, c.phase]
      .filter(Boolean).join(" · ");
    const tip = c.central_objective ? `${head}\n\n${c.central_objective}` : head;
    const text = c.central_objective || head;
    return canPlan ? (
      <button type="button" className={styles.objText} title={tip}
        onClick={() => setPlanEditing({ playerId, cycleId: c.id })}>{text}</button>
    ) : <Link href={`/planificacion-kine/microciclo/${c.id}`} className={styles.objText} title={tip}>{text}</Link>;
  };

  const renderCell = (playerId: string, date: string) => {
    const list = tasksBy.get(`${playerId}|${date}`) ?? [];
    const plan = week?.cycle_days[playerId]?.[date];
    const cyc = week?.cycles[playerId];
    const planTip = plan ? [plan.label, plan.location, plan.target_rpe != null ? `RPE ${plan.target_rpe}` : ""]
      .filter(Boolean).join(" · ") + (plan.objective ? `\n\n${plan.objective}` : "") : "";
    return (
      <div className={styles.cell}>
        {plan && cyc && (
          <button type="button" className={styles.dayPlan} title={planTip}
            style={{ borderLeftColor: LOAD_COLORS[plan.load_level] ?? "#94a3b8" }}
            onClick={() => (canPlan ? setPlanEditing({ playerId, cycleId: cyc.id }) : router.push(`/planificacion-kine/microciclo/${cyc.id}`))}>
            <span className={styles.dayPlanLabel}>{plan.label || "Plan"}</span>
            {plan.objective && <span className={styles.dayPlanText}>{plan.objective}</span>}
          </button>
        )}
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
    <div className={printing ? `${styles.page} ${styles.printingPage}` : styles.page}>
      <header className={styles.header}>
        <div>
          <h1 className={styles.h1}><Dumbbell size={20} aria-hidden="true" /> Planificación kinésica</h1>
          <p className={styles.sub}>{categoryName} · cada área planifica lo suyo para la semana.</p>
        </div>
        {vista === "semana" && week && (
          <div className={styles.headerActions}>
            <button type="button" className={styles.secondaryBtn} onClick={() => setPrinting({ kind: "week" })}>
              <Printer size={15} aria-hidden="true" /> Descargar semana
            </button>
            {canPlan && <>
            <button type="button" className={styles.secondaryBtn} onClick={onCopy}>
              <Copy size={15} aria-hidden="true" /> Copiar semana anterior
            </button>
            <button type="button" className={styles.primaryBtn} onClick={() => setApplyOpen(true)}>
              <Layers size={15} aria-hidden="true" /> Aplicar protocolo
            </button>
            </>}
          </div>
        )}
      </header>

      <div className={styles.viewTabs} role="tablist" aria-label="Vista">
        <button type="button" role="tab" aria-selected={vista === "semana"}
          className={vista === "semana" ? styles.viewOn : styles.view} onClick={() => setUrl({ vista: "" })}>Semana</button>
        <button type="button" role="tab" aria-selected={vista === "hoy"}
          className={vista === "hoy" ? styles.viewOn : styles.view} onClick={() => setUrl({ vista: "hoy" })}>Mi día</button>
        <button type="button" role="tab" aria-selected={vista === "cumplimiento"}
          className={vista === "cumplimiento" ? styles.viewOn : styles.view} onClick={() => setUrl({ vista: "cumplimiento" })}>Cumplimiento</button>
      </div>

      {vista === "cumplimiento" ? (
        <ComplianceView categoryId={categoryId} desde={sp.get("desde") ?? ""} hasta={sp.get("hasta") ?? ""}
          area={areaFilter} onRange={(d, h) => setUrl({ desde: d, hasta: h })}
          areas={(meta?.areas ?? []).filter((a) => a.is_active)} onArea={(id) => setUrl({ area: id })} />
      ) : vista === "hoy" ? (
        <DayView categoryId={categoryId} date={sp.get("fecha") ?? ""} areaFilter={areaFilter}
          onDate={(d) => setUrl({ fecha: d })} all={sp.get("todas") === "1"}
          onAll={(v) => setUrl({ todas: v ? "1" : "" })} canSeeAll={meta?.can_coordinate ?? false}
          onPrint={(w, d, tasks) => setPrinting({ kind: "day", date: d, week: w, tasks, title: "Mi día" })} />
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
                  <th scope="col" className={styles.objCol}>
                    <div>Plan semana</div>
                    {week.objective ? (
                      canPlan ? (
                        <button type="button" className={styles.objTeam} title={week.objective}
                          onClick={() => setTeamObjOpen(true)}>{week.objective}</button>
                      ) : <span className={styles.objTeam} title={week.objective}>{week.objective}</span>
                    ) : canPlan && (
                      <button type="button" className={styles.objAdd} onClick={() => setTeamObjOpen(true)}>
                        <Plus size={12} aria-hidden="true" /> General
                      </button>
                    )}
                  </th>
                  {week.days.map((d, i) => (
                    <th key={d.date} scope="col" className={d.is_today ? styles.todayCol : undefined}>
                      <div className={styles.dayHead}>
                        <span>{DOW[i]} {fmtDay(d.date)}</span>
                        <span className={styles.dayHeadRight}>
                          {d.md && <span className={d.md === "MD" ? styles.mdMatch : styles.md}>{d.md}</span>}
                          {dayTasks(d.date).length > 0 && (
                            <button type="button" className={styles.printDay} onClick={() => printDay(d.date)}
                              title={`Descargar pauta del ${DOW[i]} ${fmtDay(d.date)} (PDF)`}
                              aria-label={`Descargar pauta del ${DOW[i]} ${fmtDay(d.date)}`}>
                              <Printer size={13} aria-hidden="true" />
                            </button>
                          )}
                        </span>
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
                      <button type="button" className={styles.playerBtn} onClick={() => openPlayer(p.id)}
                        aria-label={`Ver la semana de ${p.name}`}>{p.name}</button>
                      {p.position && <span className={styles.playerPos}>{p.position}</span>}
                      <PlayerFlags flag={week.flags[p.id]} playerId={p.id} />
                    </th>
                    <td className={styles.objCol}>{renderPlan(p.id)}</td>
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
            {week.objective && <p className={styles.objMobile}><strong>Objetivo de la semana:</strong> {week.objective}</p>}
            {dia && dayTasks(dia).length > 0 && (
              <button type="button" className={styles.secondaryBtn} onClick={() => printDay(dia)}>
                <Printer size={15} aria-hidden="true" /> Descargar pauta del día
              </button>
            )}
            <ul className={styles.cards}>
              {players.map((p) => (
                <li key={p.id} className={styles.card}>
                  <div className={styles.cardHead}>
                    <button type="button" className={styles.playerBtn} onClick={() => openPlayer(p.id)}
                      aria-label={`Ver la semana de ${p.name}`}>{p.name}</button>
                    {p.position && <span className={styles.playerPos}>{p.position}</span>}
                  </div>
                  <PlayerFlags flag={week.flags[p.id]} playerId={p.id} detail />
                  <div className={styles.objMobileRow}>{renderPlan(p.id)}</div>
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
      {teamObjOpen && week && categoryId && (
        <ObjectiveModal
          title={`Objetivo de la semana · ${week.category.name}`}
          initial={week.objective}
          onClose={() => setTeamObjOpen(false)}
          onSave={async (text) => {
            await saveWeekObjective({ category_id: categoryId, start: week.start, text });
            toast.success(text ? "Objetivo guardado." : "Objetivo borrado.");
            setTeamObjOpen(false);
            setReload((n) => n + 1);
          }}
        />
      )}
      {planEditing && week && (
        <PlanModal
          playerName={week.players.find((p) => p.id === planEditing.playerId)?.name ?? ""}
          playerId={planEditing.playerId}
          cycleId={planEditing.cycleId}
          weekStart={week.start}
          onClose={() => setPlanEditing(null)}
          onSaved={() => { setPlanEditing(null); setReload((n) => n + 1); }}
        />
      )}
      {printing && (printing.kind === "day" ? (printing.week ?? week) : week) && (
        <div className={styles.printDoc}>
          {printing.kind === "week"
            ? <WeekSheet week={week!} tasksBy={tasksBy} players={players} />
            : <DayPauta week={(printing.week ?? week)!} date={printing.date} title={printing.title}
                tasks={printing.tasks ?? dayTasks(printing.date)} />}
        </div>
      )}
      {playerModal}
    </div>
  );
}

/** «Plan semana» de un jugador: el formulario del microciclo en un modal.
 *  Nuevo = la semana visible (lunes a domingo); se puede acortar. */
function PlanModal({ playerName, playerId, cycleId, weekStart, onClose, onSaved }: {
  playerName: string; playerId: string; cycleId: string | null; weekStart: string;
  onClose: () => void; onSaved: () => void;
}) {
  const [cycle, setCycle] = useState<KineCycleFull | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!cycleId) return;
    let cancelled = false;
    fetchCycle(cycleId).then((c) => { if (!cancelled) setCycle(c); })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar el plan."); });
    return () => { cancelled = true; };
  }, [cycleId]);
  return (
    <Modal open title={`Plan de la semana · ${playerName}`} onClose={onClose} fullScreenOnMobile>
      {cycleId && (
        <p className={styles.muted}>
          <Link href={`/planificacion-kine/microciclo/${cycleId}`}>Ver la hoja (y descargar PDF) →</Link>
        </p>
      )}
      {error ? <div className={styles.error} role="alert">{error}</div>
        : cycleId && !cycle ? <p className={styles.muted}>Cargando…</p>
          : <CycleForm inModal playerId={playerId} cycle={cycle} start={weekStart} end={addDays(weekStart, 6)}
              onSaved={onSaved} onCancel={onClose} />}
    </Modal>
  );
}

function ObjectiveModal({ title, initial, onClose, onSave }: {
  title: string; initial: string; onClose: () => void; onSave: (text: string) => Promise<void>;
}) {
  const [text, setText] = useState(initial);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await onSave(text.trim());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo guardar.");
      setSaving(false);
    }
  };
  return (
    <Modal open title={title} onClose={onClose} fullScreenOnMobile>
      <form className={styles.form} onSubmit={submit}>
        {error && <div id="obj-error" className={styles.error} role="alert">{error}</div>}
        <label className={styles.field}><span>Objetivo</span>
          <textarea rows={4} maxLength={500} value={text} autoFocus
            placeholder="Ej.: fuerza excéntrica de isquios y progresión de carrera a HSR"
            aria-invalid={error ? true : undefined} aria-describedby={error ? "obj-error" : undefined}
            onChange={(e) => setText(e.target.value)} /></label>
        <div className={styles.actions}>
          {initial && (
            <button type="button" className={styles.secondaryBtn} disabled={saving} onClick={() => setText("")}>Vaciar</button>
          )}
          <button type="button" className={styles.secondaryBtn} onClick={onClose}>Cancelar</button>
          <button type="submit" className={styles.primaryBtn} disabled={saving}>{saving ? "Guardando…" : "Guardar"}</button>
        </div>
      </form>
    </Modal>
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

/** «Mi día»: lo que me toca hoy (o el día elegido) y con qué jugadores, en
 *  el orden de la sesión, para registrarlo ahí mismo. «Todas» muestra lo de
 *  todas mis áreas (la coordinación: todo el día). */
function DayView({ categoryId, date, areaFilter, onDate, all, onAll, canSeeAll, onPrint }: {
  categoryId: string; date: string; areaFilter: string; onDate: (d: string) => void;
  all: boolean; onAll: (v: boolean) => void; canSeeAll: boolean;
  onPrint: (week: KineWeekData, date: string, tasks: KineTask[]) => void;
}) {
  const { toast } = useToast();
  const [data, setData] = useState<Awaited<ReturnType<typeof fetchDay>> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [printBusy, setPrintBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetchDay(categoryId, date, !all)
      .then((d) => { if (!cancelled) { setData(d); setError(null); } })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar el día."); });
    return () => { cancelled = true; };
  }, [categoryId, date, all]);

  const day = data?.date ?? date;
  const tasks = (data?.tasks ?? []).filter((t) => !areaFilter || t.area.id === areaFilter);
  const pending = tasks.filter((t) => t.status === "planned").length;
  const players = [...new Map(tasks.map((t) => [t.player_id, t.player_name])).entries()]
    .sort((a, b) => a[1].localeCompare(b[1]));
  const groups = stageGroups(tasks);

  const print = async () => {
    if (!day) return;
    setPrintBusy(true);
    try {
      onPrint(await fetchWeek(categoryId, day), day, tasks);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "No se pudo preparar el PDF.");
    } finally {
      setPrintBusy(false);
    }
  };

  return (
    <div className={styles.dayView}>
      <div className={styles.toolbar}>
        <div className={styles.weekNav}>
          <button type="button" aria-label="Día anterior" onClick={() => day && onDate(addDays(day, -1))}><ChevronLeft size={16} /></button>
          <span className={styles.weekLabel}>
            {day ? parse(day).toLocaleDateString("es-CL", { weekday: "long", day: "numeric", month: "long" }) : "…"}
          </span>
          <button type="button" aria-label="Día siguiente" onClick={() => day && onDate(addDays(day, 1))}><ChevronRight size={16} /></button>
          {date && <button type="button" className={styles.todayBtn} onClick={() => onDate("")}>Hoy</button>}
        </div>
        <div className={styles.segmented} role="group" aria-label="Qué tareas ver">
          <button type="button" aria-pressed={!all} className={!all ? styles.segOn : styles.seg} onClick={() => onAll(false)}>Mis tareas</button>
          <button type="button" aria-pressed={all} className={all ? styles.segOn : styles.seg} onClick={() => onAll(true)}>
            {canSeeAll ? "Todo el día" : "Todas mis áreas"}
          </button>
        </div>
        {tasks.length > 0 && (
          <button type="button" className={styles.secondaryBtn} onClick={print} disabled={printBusy}>
            <Printer size={15} aria-hidden="true" /> {printBusy ? "Preparando…" : "Descargar PDF"}
          </button>
        )}
      </div>
      {error && <div className={styles.error} role="alert">{error}</div>}
      {!data ? <p className={styles.muted}>Cargando…</p> : tasks.length === 0 ? (
        <p className={styles.muted}>
          {all ? "No hay tareas planificadas para este día." : "No tienes tareas asignadas para este día."}
        </p>
      ) : (
        <>
          <div className={styles.daySummary}>
            <p>
              <strong>{tasks.length} {tasks.length === 1 ? "tarea" : "tareas"}</strong> con{" "}
              <strong>{players.length} {players.length === 1 ? "jugador" : "jugadores"}</strong>
              {pending > 0 ? ` · ${pending} sin registrar` : " · todo registrado"}
            </p>
            <ul className={styles.dayPlayers}>
              {players.map(([id, name]) => (
                <li key={id}>{name}<PlayerFlags flag={data.flags[id]} playerId={id} /></li>
              ))}
            </ul>
          </div>
          {groups.map(([label, color, list]) => (
            <section key={label} className={styles.dayStage}>
              <h3 style={{ borderLeftColor: color }}>{label} <span className={styles.muted}>· {list.length}</span></h3>
              <div className={styles.recordList}>
                {[...list].sort((a, b) => a.player_name.localeCompare(b.player_name)).map((t) => (
                  <RecordCard key={`${t.id}-${t.status}-${t.progress}`} task={t} reasons={data.reasons} playerName={t.player_name}
                    flags={<PlayerFlags flag={data.flags[t.player_id]} playerId={t.player_id} detail />}
                    onChange={(nt, msg) => {
                      toast.success(msg);
                      setData((d) => d && { ...d, tasks: d.tasks.map((x) => (x.id === nt.id ? { ...nt, player_name: x.player_name } : x)) });
                    }} />
                ))}
              </div>
            </section>
          ))}
        </>
      )}
    </div>
  );
}

export default function PlanificacionKinePage() {
  return <Suspense fallback={null}><SemanaInner /></Suspense>;
}

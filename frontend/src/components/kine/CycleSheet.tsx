"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Pencil, Plus, Printer, Trash2 } from "lucide-react";

import { ApiError } from "@/lib/api";
import { useBreadcrumbLabel } from "@/components/layout/Breadcrumbs";
import { useConfirm } from "@/components/ui/ConfirmDialog/ConfirmDialog";
import { useToast } from "@/components/ui/Toast/Toast";
import { type KineCycleFull, LOAD_COLORS, ddmm, deleteCycle, dowLong, fetchCycle } from "@/lib/kinePlan";
import CycleForm, { LEVELS, fmtDate, range } from "./CycleForm";
import { GpsLine } from "./GpsLine";
import styles from "./Sheet.module.css";

/** "Planificación ejecutiva de microciclo": un jugador, un rango de fechas
 *  libre, el objetivo, las restricciones para el cuerpo técnico, el perfil de
 *  carga proyectado y un plan por día. */

/** Perfil de carga proyectada: una barra por día (RPE objetivo), coloreada
 *  por el nivel de carga del día; etiqueta del día debajo, valor encima. */
function LoadProfile({ days }: { days: KineCycleFull["days"] }) {
  const max = 10;
  return (
    <div role="img" aria-label={`RPE objetivo por día: ${days.map((d) => `${d.label || ddmm(d.date)} ${d.target_rpe ?? "sin RPE"}`).join(", ")}`}>
      <div className={styles.bars}>
        {days.map((d) => (
          <div key={d.date} className={styles.barCol}
            title={`${dowLong(d.date)} ${ddmm(d.date)}${d.label ? ` · ${d.label}` : ""} · ${d.load_label || "Sin nivel"} · RPE ${d.target_rpe ?? "—"}`}>
            <span className={styles.barVal}>{d.target_rpe ?? ""}</span>
            <span className={styles.bar}
              style={{ height: `${((d.target_rpe ?? 0) / max) * 100}%`, background: LOAD_COLORS[d.load_level] ?? "#cbd5e1" }} />
          </div>
        ))}
      </div>
      <div className={styles.barLabels} aria-hidden="true">
        {days.map((d) => <span key={d.date}>{d.label || ddmm(d.date)}</span>)}
      </div>
    </div>
  );
}

export default function CycleSheet({ id, playerId, start }: { id?: string; playerId?: string; start?: string }) {
  const router = useRouter();
  const { toast } = useToast();
  const { confirm } = useConfirm();
  const setCrumb = useBreadcrumbLabel();
  const [cycle, setCycle] = useState<KineCycleFull | null>(null);
  const [editing, setEditing] = useState(!id);
  const [error, setError] = useState<string | null>(null);
  const pid = cycle?.player_id ?? playerId ?? "";

  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    fetchCycle(id).then((c) => { if (!cancelled) setCycle(c); })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar el microciclo."); });
    return () => { cancelled = true; };
  }, [id]);

  useEffect(() => {
    if (id && cycle) setCrumb(id, `${cycle.player.name} · ${ddmm(cycle.start_date)}–${ddmm(cycle.end_date)}`);
  }, [id, cycle, setCrumb]);

  const remove = async () => {
    if (!cycle) return;
    const ok = await confirm({
      title: "Eliminar microciclo", variant: "danger", confirmLabel: "Eliminar",
      message: `Se elimina el microciclo de ${cycle.player.name} (${ddmm(cycle.start_date)}–${ddmm(cycle.end_date)}). Las sesiones de esos días se conservan.`,
    });
    if (!ok) return;
    try {
      await deleteCycle(cycle.id);
      toast.success("Microciclo eliminado.");
      router.replace(`/planificacion-kine?jugador=${cycle.player_id}&jsem=${cycle.start_date}`);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "No se pudo eliminar.");
    }
  };

  if (error && id && !cycle) return <div className={styles.page}><div className={styles.error} role="alert">{error}</div></div>;
  if (id && !cycle) return <div className={styles.page}><p className={styles.muted}>Cargando…</p></div>;

  // ── edición ──────────────────────────────────────────────────────────────
  if (editing) {
    return (
      <CycleForm playerId={pid} cycle={cycle} start={start}
        onSaved={(c) => {
          if (!id) { router.replace(`/planificacion-kine/microciclo/${c.id}`); return; }
          setCycle(c);
          setEditing(false);
        }}
        onCancel={() => (id ? setEditing(false) : router.back())} />
    );
  }

  // ── vista ────────────────────────────────────────────────────────────────
  const c = cycle!;
  const inj = c.injuries.find((x) => x.episode_id === c.injury_day?.episode_id) ?? c.injuries[c.injuries.length - 1];
  const used = new Set<string>(c.days.map((d) => d.load_level).filter(Boolean));
  return (
    <div className={styles.page}>
      <div className={`${styles.toolbar} ${styles.noPrint}`}>
        <Link href={`/planificacion-kine?jugador=${c.player_id}&jsem=${c.start_date}`} className={styles.link}>Semana de {c.player.name} →</Link>
        <span className={styles.spacer} />
        <button type="button" className={styles.secondaryBtn} onClick={() => window.print()}>
          <Printer size={15} aria-hidden="true" /> Descargar PDF
        </button>
        {c.can_edit && (
          <>
            <button type="button" className={styles.dangerBtn} onClick={remove}><Trash2 size={15} aria-hidden="true" /> Eliminar</button>
            <button type="button" className={styles.primaryBtn} onClick={() => setEditing(true)}><Pencil size={15} aria-hidden="true" /> Editar</button>
          </>
        )}
      </div>

      <header className={styles.cycleHead}>
        <div>
          <p className={styles.kicker}>Planificación ejecutiva de microciclo</p>
          <h1 className={styles.sheetTitle}>{c.player.name}</h1>
          <dl className={styles.cycleFacts}>
            <div><dt>Diagnóstico / cuadro clínico</dt><dd>{inj?.title ?? "—"}</dd></div>
            <div><dt>Fecha lesión</dt><dd>{inj ? fmtDate(inj.inicio) : "—"}</dd></div>
            <div><dt>Estado plantel (RTP)</dt><dd>{c.rtp_status || "—"}</dd></div>
            <div><dt>Fase actual</dt><dd>{c.phase || "—"}</dd></div>
            <div><dt>Kinesiólogo responsable</dt><dd>{c.responsible || "—"}</dd></div>
          </dl>
        </div>
        <dl className={styles.cycleFacts}>
          <div><dt>Microciclo</dt><dd>{c.title || `${ddmm(c.start_date)}–${ddmm(c.end_date)}`}</dd></div>
          <div><dt>Evolución</dt><dd>{c.injury_day ? `Día ${c.injury_day.day} (Sem. ${c.injury_day.week})` : "—"}</dd></div>
          <div><dt>Inicio</dt><dd>{fmtDate(c.start_date)}</dd></div>
          <div><dt>Duración</dt><dd>{c.length} días</dd></div>
        </dl>
      </header>

      <div className={styles.cards3}>
        <section className={styles.panel}><h3>Objetivo central del microciclo</h3><p>{c.central_objective || "—"}</p></section>
        <section className={`${styles.panel} ${styles.panelWarn}`}><h3>Disponibilidad y restricciones para cuerpo técnico</h3><p>{c.availability || "—"}</p></section>
        <section className={styles.panel}>
          <h3>Perfil de carga proyectada</h3>
          <div className={styles.profileNums}>
            <span>Días activos<strong>{c.active_days} / {c.length}</strong></span>
            <span>Carga media<strong>{c.rpe_avg != null ? `RPE ${c.rpe_avg}` : "—"}</strong></span>
          </div>
          {c.days.length > 0 ? <LoadProfile days={c.days} /> : <p className={styles.muted}>Sin días planificados.</p>}
        </section>
      </div>

      {used.size > 0 && (
        <div className={styles.legend} aria-label="Niveles de carga">
          {LEVELS.filter((l) => used.has(l.value)).map((l) => (
            <span key={l.value}><span className={styles.swatch} style={{ background: LOAD_COLORS[l.value] }} />{l.label}</span>
          ))}
        </div>
      )}

      <div className={styles.days}>
        {range(c.start_date, c.end_date).map((d, i) => {
          const day = c.days.find((x) => x.date === d);
          const color = day?.load_level ? LOAD_COLORS[day.load_level] : "#94a3b8";
          const gps = c.gps[d];
          return (
            <article key={d} className={styles.day} style={{ borderTopColor: color }}>
              <div className={styles.dayHead}>
                <div><span className={styles.dayN}>Día {i + 1}</span><strong> {dowLong(d)}</strong><small>{ddmm(d)}</small></div>
                {day?.label && <span className={styles.dayLabel}>{day.label}</span>}
              </div>
              <div className={styles.dayBody}>
                {day?.load_label && (
                  <span className={styles.loadPill} style={{ borderColor: color, color }}>{day.load_label}</span>
                )}
                {day?.objective ? <p className={styles.dayObj}>{day.objective}</p> : <p className={styles.muted}>Sin objetivo.</p>}
                <div className={styles.daySessions}>
                  {(day?.sessions ?? []).map((s) => (
                    <Link key={s.id} href={`/planificacion-kine/sesion/${s.id}`} className={styles.link}>
                      Sesión{s.objective ? `: ${s.objective}` : ""} →
                    </Link>
                  ))}
                  {c.can_edit && (
                    <Link href={`/planificacion-kine/sesion/nueva?jugador=${c.player_id}&fecha=${d}`} className={`${styles.link} ${styles.noPrint}`}>
                      <Plus size={12} aria-hidden="true" /> Planificar sesión
                    </Link>
                  )}
                </div>
                {gps && <GpsLine g={gps} />}
              </div>
              <div className={styles.dayFoot}>
                <span>{day?.location || ""}</span>
                {day?.target_rpe != null && <span className={styles.rpe}>RPE {day.target_rpe}</span>}
              </div>
            </article>
          );
        })}
      </div>

      <div className={styles.twoCol}>
        <section className={styles.note}><h3>Criterio de progresión / hito de control</h3><p>{c.progression_criterion || "—"}</p></section>
        <section className={styles.note}><h3>Proyección próximo ciclo</h3><p>{c.next_projection || "—"}</p></section>
      </div>
      {c.created_by && <p className={styles.footnote}>Planificado por {c.created_by}</p>}
    </div>
  );
}

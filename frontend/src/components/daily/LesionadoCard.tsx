"use client";

import React, { useId, useState } from "react";
import Link from "next/link";
import StaleInjuryNote from "@/components/injuries/StaleInjuryNote";
import { AlertTriangle, ArrowUpRight, CalendarClock, ChevronDown, ClipboardList, MessageSquarePlus, Pencil, Trash2 } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import { useConfirm } from "@/components/ui/ConfirmDialog/ConfirmDialog";
import { useToast } from "@/components/ui/Toast/Toast";
import type { DailyLesionado, DailyNote, GpsCompare } from "./types";
import DismissAlertButton from "./DismissAlertButton";
import PlanList from "./PlanList";
import styles from "./LesionadoCard.module.css";

const nf = new Intl.NumberFormat("es-CL", { maximumFractionDigits: 1 });

function fmtDay(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(`${iso}T12:00:00`).toLocaleDateString("es-CL", {
    day: "numeric",
    month: "short",
  });
}

const STATUS_TONE: Record<string, string> = {
  injured: styles.stageCrit,
  recovery: styles.stageWarn,
  reintegration: styles.stageInfo,
};

export default function LesionadoCard({
  row,
  onAddNote,
  onAddPlan,
  onEditPlan,
  onEditNote,
  canNote,
  canDismissAlerts = false,
  plans,
  onChanged,
}: {
  row: DailyLesionado;
  onAddNote: (playerId: string) => void;
  onAddPlan: (playerId: string) => void;
  onEditPlan: (note: DailyNote) => void;
  onEditNote: (note: DailyNote) => void;
  canNote: boolean;
  /** `goals.change_alert` — shows "Descartar" on each alert. */
  canDismissAlerts?: boolean;
  plans: DailyNote[];
  onChanged: () => void;
}) {
  const { confirm } = useConfirm();
  const { toast } = useToast();
  const ep = row.episode;

  async function removeNote(n: DailyNote) {
    const ok = await confirm({
      title: "Eliminar nota",
      message: `Se eliminará la nota sobre ${row.name}. Esta acción no se puede deshacer.`,
      confirmLabel: "Eliminar",
      variant: "danger",
    });
    if (!ok) return;
    try {
      await api(`/daily-notes/${n.id}`, { method: "DELETE" });
      toast.success("Nota eliminada.");
      onChanged();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "No se pudo eliminar la nota.");
    }
  }
  return (
    <article className={styles.card}>
      <header className={styles.head}>
        <div className={styles.identity}>
          {row.photo ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={row.photo} alt="" className={styles.photo} />
          ) : (
            <span className={styles.initials}>{row.initials}</span>
          )}
          <div>
            <Link href={`/perfil/${row.player_id}`} className={styles.name}>
              {row.name}
              <ArrowUpRight size={15} aria-hidden="true" />
            </Link>
            <div className={styles.meta}>
              {row.position}
              {ep && (
                <>
                  {" · "}
                  <strong>{ep.title}</strong>
                  {ep.severity ? ` · ${ep.severity}` : ""}
                </>
              )}
            </div>
          </div>
        </div>
        <span className={`${styles.stage} ${STATUS_TONE[ep?.stage ?? row.status] ?? ""}`}>
          {ep?.stage_label ?? row.status_label}
        </span>
      </header>

      {ep && (
        <div className={styles.timeline}>
          <span className={styles.dayCount}>
            Día <strong>{ep.days_out}</strong>
          </span>
          <span className={styles.timelineItem}>desde el {fmtDay(ep.diagnosed_at)}</span>
          <span className={styles.timelineItem}>
            <CalendarClock size={13} aria-hidden="true" />
            {ep.available_at
              ? `Disponible desde ${fmtDay(ep.available_at)}`
              : ep.expected_return
                ? ep.days_to_return != null && ep.days_to_return >= 0
                  ? `Retorno estimado: ${fmtDay(ep.expected_return)} (en ${ep.days_to_return} días)`
                  : `Retorno estimado: ${fmtDay(ep.expected_return)} (vencido)`
                : "Sin retorno estimado"}
          </span>
          <StaleInjuryNote days={ep.stale_days} playerId={row.player_id} />
        </div>
      )}

      {ep?.plan && <p className={styles.plan}>{ep.plan}</p>}

      <GpsCompareBlock compare={row.gps_compare} />

      {row.alerts.length > 0 && (
        <ul className={styles.alerts}>
          {row.alerts.map((a, i) => (
            <li key={a.id ?? i} className={a.severity === "critical" ? styles.alertCrit : styles.alertWarn}>
              <AlertTriangle size={13} aria-hidden="true" />
              <span>{a.message}</span>
              {canDismissAlerts && a.id && (
                <DismissAlertButton alertId={a.id} message={a.message} onDismissed={onChanged} />
              )}
            </li>
          ))}
        </ul>
      )}

      {plans.length > 0 && (
        <PlanList plans={plans} canNote={canNote} onEdit={onEditPlan} onChanged={onChanged} />
      )}

      <footer className={styles.foot}>
        <div className={styles.notes}>
          {row.notes.length === 0 ? (
            <span className={styles.noNotes}>Sin notas para hoy.</span>
          ) : (
            row.notes.map((n) => (
              <div key={n.id} className={styles.note}>
                <span className={styles.noteDept}>{n.department?.name ?? "General"}</span>
                <span className={styles.noteText}>{n.text}</span>
                {n.mine && (
                  <span className={styles.noteActions}>
                    <button
                      type="button"
                      className={styles.noteEdit}
                      onClick={() => onEditNote(n)}
                      aria-label="Editar nota"
                    >
                      <Pencil size={13} aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      className={styles.noteDel}
                      onClick={() => removeNote(n)}
                      aria-label="Eliminar nota"
                    >
                      <Trash2 size={13} aria-hidden="true" />
                    </button>
                  </span>
                )}
              </div>
            ))
          )}
        </div>
        {canNote && (
          <span className={styles.noteBtns}>
            <button className={styles.noteBtn} onClick={() => onAddNote(row.player_id)}>
              <MessageSquarePlus size={14} aria-hidden="true" />
              Nota
            </button>
            <button className={styles.noteBtn} onClick={() => onAddPlan(row.player_id)}>
              <ClipboardList size={14} aria-hidden="true" />
              Plan
            </button>
          </span>
        )}
      </footer>
    </article>
  );
}

// "Hoy vs. cuando estaba OK" — per-session training GPS, current week of
// work vs. the healthy pre-injury baseline. Meter toward 100% (= habitual).
/** Collapsed by default: the comparison only matters for some injuries (a
 *  muscle injury back on the pitch, not a broken hand), and open it took most
 *  of every card. The header stays visible closed — it still says whether
 *  there is field work since the injury — and the chevron opens the rows. */
function GpsCompareBlock({ compare }: { compare: GpsCompare | null }) {
  const [abierto, setAbierto] = useState(false);
  const rowsId = useId();
  if (!compare) {
    return <p className={styles.noGps}>Sin datos GPS para comparar.</p>;
  }
  const withCurrent = compare.metrics.some((m) => m.current !== null);
  const ventana = withCurrent && compare.current_to
    ? `semana al ${fmtDay(compare.current_to)} vs. ${compare.baseline_days / 7} sem. previas a la lesión`
    : "sin trabajo de cancha desde la lesión";
  if (!withCurrent) {
    // Nothing to expand: the header alone is the whole message.
    return (
      <div className={styles.gps}>
        <div className={styles.gpsHead}>
          <span>GPS · actual vs. habitual pre-lesión</span>
          <span className={styles.gpsWindow}>{ventana}</span>
        </div>
      </div>
    );
  }
  return (
    <div className={styles.gps}>
      <button type="button" className={`${styles.gpsHead} ${styles.gpsToggle}`}
        aria-expanded={abierto} aria-controls={rowsId} onClick={() => setAbierto((v) => !v)}>
        <span className={styles.gpsTitle}>
          <ChevronDown size={14} aria-hidden="true"
            className={`${styles.gpsChevron} ${abierto ? styles.gpsChevronOpen : ""}`} />
          GPS · actual vs. habitual pre-lesión
        </span>
        <span className={styles.gpsWindow}>{ventana}</span>
      </button>
      {abierto && (
        <div className={styles.gpsRows} id={rowsId}>
          {compare.metrics.map((m) => (
            <div key={m.key} className={styles.gpsRow}>
              <span className={styles.gpsLabel}>{m.label}</span>
              <span className={styles.gpsValue}>
                {m.current !== null ? `${nf.format(m.current)} ${m.unit}` : "—"}
                <span className={styles.gpsBaseline}>
                  {" "}/ {m.baseline !== null ? nf.format(m.baseline) : "—"}
                </span>
              </span>
              <Meter pct={m.pct} />
              <span className={styles.gpsPct}>{m.pct !== null ? `${m.pct}%` : "—"}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// Fill toward the 100% tick (the habitual value); capped at 130% so an
// overshoot stays readable. Single accent hue — the % text carries the value.
const METER_MAX = 130;

function Meter({ pct }: { pct: number | null }) {
  if (pct === null) return <span className={styles.meterEmpty} aria-hidden="true" />;
  const width = Math.min(pct, METER_MAX) / METER_MAX * 100;
  return (
    <span className={styles.meter} aria-hidden="true">
      <span className={styles.meterFill} style={{ width: `${width}%` }} />
      <span className={styles.meterTick} style={{ left: `${(100 / METER_MAX) * 100}%` }} />
    </span>
  );
}

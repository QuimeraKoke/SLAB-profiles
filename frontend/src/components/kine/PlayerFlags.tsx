"use client";

import React, { useRef, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { AlertTriangle } from "lucide-react";

import type { PlayerFlag } from "@/lib/kinePlan";
import styles from "./PlayerFlags.module.css";

/** Lo que el kine debe ver al planificar a un jugador: si está lesionado o en
 *  reintegro, y sus alertas activas (cantidad + la más grave). El ⚠ lleva a
 *  la pestaña Alertas del perfil. Con `detail`, además lista los mensajes
 *  (en el celular no hay hover). Color + texto, nunca sólo color.
 *
 *  Tooltip propio (no el `title` del navegador, que tarda ~1 s y es chico):
 *  aparece al instante al pasar el cursor o enfocar con teclado, y se dibuja
 *  en un portal con posición fija para que el scroll de la grilla no lo corte. */

const SEV_LABEL: Record<string, string> = { critical: "Crítica", warning: "Advertencia", info: "Info" };
const FULLER: Record<string, string> = { Minima: "Mínima" };

function fmtDate(s: string): string {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("es-CL", { day: "numeric", month: "short" });
}

/** Una línea por lesión abierta: qué es · etapa · días · retorno estimado. */
function InjuryLines({ injuries, className }: { injuries: NonNullable<PlayerFlag["injuries"]>; className: string }) {
  return (
    <ul className={className}>
      {injuries.map((i, k) => (
        <li key={k}>
          <strong>{i.title}</strong>
          {[
            i.stage,
            i.days != null ? `día ${i.days}${i.since ? ` (desde ${fmtDate(i.since)})` : ""}` : "",
            i.severity ? `severidad ${FULLER[i.severity] ?? i.severity} (provisoria)` : "",
            i.expected_return ? `retorno estimado ${fmtDate(i.expected_return)}` : "",
            i.stale_days != null ? `⚠ sin actualizar hace ${i.stale_days} días: ¿sigue lesionado?` : "",
          ].filter(Boolean).map((x) => <span key={x}> · {x}</span>)}
        </li>
      ))}
    </ul>
  );
}

export default function PlayerFlags({ flag, playerId, detail = false }: {
  flag?: PlayerFlag; playerId: string; detail?: boolean;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const [tip, setTip] = useState<{ x: number; y: number; above: boolean } | null>(null);

  if (!flag || (!flag.alerts && !flag.status && !flag.injuries?.length)) return null;
  const sev = flag.severity ?? "info";
  const label = [flag.status_label, flag.alerts ? `${flag.alerts} alerta${flag.alerts === 1 ? "" : "s"} activa${flag.alerts === 1 ? "" : "s"}` : ""]
    .filter(Boolean).join(" · ");

  const show = () => {
    const r = ref.current?.getBoundingClientRect();
    if (!r) return;
    const above = r.bottom + 220 > window.innerHeight;
    setTip({ x: Math.min(r.left, window.innerWidth - 360), y: above ? r.top - 8 : r.bottom + 8, above });
  };
  const hide = () => setTip(null);

  return (
    <span className={styles.wrap}>
      <span ref={ref} className={styles.row} onMouseEnter={show} onMouseLeave={hide} onFocus={show} onBlur={hide}>
        {flag.status && (
          <span className={`${styles.status} ${styles[`st_${flag.status}`] ?? ""}`}>{flag.status_label}</span>
        )}
        {flag.alerts > 0 && (
          <Link href={`/perfil/${playerId}?tab=alertas`} className={`${styles.alert} ${styles[`sev_${sev}`]}`}
            aria-label={`${label}. Ver alertas del jugador`} onClick={(e) => e.stopPropagation()}>
            <AlertTriangle size={12} aria-hidden="true" /> {flag.alerts}
          </Link>
        )}
      </span>
      {detail && flag.injuries && flag.injuries.length > 0 && (
        <InjuryLines injuries={flag.injuries} className={styles.messages} />
      )}
      {detail && flag.messages.length > 0 && (
        <ul className={styles.messages}>
          {flag.messages.map((m, i) => <li key={i}>{m}</li>)}
        </ul>
      )}
      {tip && !detail && typeof document !== "undefined" && createPortal(
        <div role="tooltip" className={`${styles.tip} ${tip.above ? styles.tipAbove : ""}`}
          style={{ left: tip.x, top: tip.y }}>
          {flag.status_label && (
            <div className={styles.tipRow}>
              <span className={`${styles.status} ${styles[`st_${flag.status}`] ?? ""}`}>{flag.status_label}</span>
            </div>
          )}
          {flag.injuries && flag.injuries.length > 0 && (
            <InjuryLines injuries={flag.injuries} className={styles.tipInjuries} />
          )}
          {flag.alerts > 0 && (
            <>
              <div className={styles.tipHead}>
                {flag.alerts} alerta{flag.alerts === 1 ? "" : "s"} activa{flag.alerts === 1 ? "" : "s"}
                <span className={`${styles.alert} ${styles[`sev_${sev}`]}`}>{SEV_LABEL[sev]}</span>
              </div>
              <ul className={styles.tipList}>
                {flag.messages.map((m, i) => <li key={i}>{m}</li>)}
                {flag.alerts > flag.messages.length && <li className={styles.tipMore}>y {flag.alerts - flag.messages.length} más…</li>}
              </ul>
              <div className={styles.tipFoot}>Clic en ⚠ para ver todas las alertas</div>
            </>
          )}
        </div>,
        document.body,
      )}
    </span>
  );
}

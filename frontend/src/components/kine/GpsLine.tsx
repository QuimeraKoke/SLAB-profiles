import React from "react";

import type { GpsDay } from "@/lib/kinePlan";
import styles from "./Sheet.module.css";

const fmt = (n: number | undefined, unit = "") =>
  n == null ? null : `${Math.round(n).toLocaleString("es-CL")}${unit}`;

/** Una línea con el GPS de un día: distancia, HSR, sprint, acc/dec, Vmax. */
export function GpsLine({ g }: { g: GpsDay }) {
  const parts: [string, string | null][] = [
    ["Distancia", fmt(g.tot_dist, " m")],
    ["HSR", fmt(g.hsr, " m")],
    ["Sprint", fmt(g.sprint_dist, " m")],
    ["Acc+Dec", fmt(g.acc_dec)],
    ["Vmax", g.max_vel != null ? `${g.max_vel.toFixed(1)} km/h` : null],
    ["Duración", fmt(g.tot_dur, " min")],
  ];
  return (
    <span className={styles.gps}>
      {g.match && <span className={styles.gpsTag}>Partido</span>}
      {g.sessions > 1 && <span className={styles.gpsTag}>{g.sessions} registros</span>}
      {parts.filter(([, v]) => v != null).map(([k, v]) => (
        <span key={k}><span className={styles.gpsKey}>{k}</span> {v}</span>
      ))}
    </span>
  );
}

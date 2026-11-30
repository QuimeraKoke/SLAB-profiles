import Link from "next/link";
import { AlertTriangle } from "lucide-react";

import styles from "./StaleInjuryNote.module.css";

/** "Sin actualizar hace N días — ¿sigue lesionado?" para una lesión abierta
 *  que nadie toca hace más de INJURY_STALE_DAYS (backend
 *  exams/injury_metrics.py). Suele ser una lesión que se olvidó cerrar y deja
 *  al jugador como "Lesionado" aunque ya juegue. El link abre sus lesiones,
 *  donde se da de alta o se actualiza la etapa. */
export default function StaleInjuryNote({ days, playerId, compact = false }: {
  days: number | null | undefined; playerId?: string; compact?: boolean;
}) {
  if (days == null) return null;
  const text = compact ? `Sin actualizar hace ${days} días` : `Sin actualizar hace ${days} días — ¿sigue lesionado?`;
  return (
    <span className={compact ? styles.compact : styles.note} role="note">
      <AlertTriangle size={13} aria-hidden="true" />
      {playerId ? (
        <Link href={`/perfil/${playerId}?tab=lesiones`} className={styles.link}>{text}</Link>
      ) : text}
    </span>
  );
}

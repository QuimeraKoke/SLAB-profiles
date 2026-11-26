"use client";

import React, { useEffect, useState } from "react";
import { Clock } from "lucide-react";

import { ApiError } from "@/lib/api";
import { useToast } from "@/components/ui/Toast/Toast";
import {
  type AlertExpiry,
  type AlertExpirySource,
  EXPIRY_OPTIONS,
  fetchAlertExpiry,
  saveAlertExpiry,
} from "@/lib/alertRules";
import styles from "./AcwrConfigSection.module.css";

interface Props {
  categoryId: string;
  canEdit: boolean;
}

/** Caducidad de las alertas que NO salen de una regla (molestia, ACWR, carga
 *  GPS): cuántos días siguen visibles desde que aparecen. Las reglas de umbral
 *  tienen la suya en su propio formulario. Backend: goals/expiry.py. */
export default function ExpirySection({ categoryId, canEdit }: Props) {
  const { toast } = useToast();
  const [cfg, setCfg] = useState<AlertExpiry | null>(null);
  const [draft, setDraft] = useState<Record<string, number>>({});
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetchAlertExpiry(categoryId)
      .then((c) => {
        if (cancelled) return;
        setCfg(c);
        setDraft(Object.fromEntries(c.sources.map((s) => [s.key, s.days])));
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [categoryId]);

  if (!cfg) return null;
  const dirty = cfg.sources.some((s) => draft[s.key] !== s.days);

  const save = async () => {
    setSaving(true);
    try {
      const c = await saveAlertExpiry(categoryId, draft as Partial<Record<AlertExpirySource["key"], number>>);
      setCfg(c);
      toast.success("Caducidad de alertas guardada.");
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "No se pudo guardar.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className={styles.card}>
      <button type="button" className={styles.head} onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <span className={styles.headTitle}>
          <Clock size={18} aria-hidden="true" /> Caducidad de alertas
        </span>
        <span className={styles.headMeta}>
          {cfg.sources.map((s) => `${s.label.split(" ")[0]} ${s.days === 0 ? "∞" : `${s.days}d`}`).join(" · ")}
          <span className={styles.chev}>{open ? "▴" : "▾"}</span>
        </span>
      </button>

      {open && (
        <div className={styles.body}>
          <p className={styles.intro}>
            Cuántos días sigue visible una alerta desde que aparece. Con <strong>2 días</strong>, una
            alerta de hoy se ve hoy y mañana, y pasado mañana se resuelve sola. Si la condición se
            repite mientras está activa, el plazo vuelve a empezar. Las reglas de umbral (CK,
            wellness…) tienen su propia caducidad en cada regla; las alertas WADA, de objetivos y
            manuales no caducan.
          </p>
          <div className={styles.varGrid}>
            {cfg.sources.map((s) => (
              <label key={s.key} className={styles.field}>
                <span className={styles.lbl}>{s.label}</span>
                <select
                  className={styles.input}
                  value={draft[s.key]}
                  disabled={!canEdit}
                  onChange={(e) => setDraft((d) => ({ ...d, [s.key]: Number(e.target.value) }))}
                >
                  {EXPIRY_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </label>
            ))}
          </div>
          {canEdit && (
            <div className={styles.actions}>
              <button type="button" className={styles.saveBtn} disabled={!dirty || saving} onClick={save}>
                {saving ? "Guardando…" : "Guardar caducidad"}
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

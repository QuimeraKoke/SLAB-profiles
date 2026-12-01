"use client";

import React from "react";

import { TENANT_BASE } from "@/lib/tenant";
import type { PlatformCategoryIn } from "@/lib/types";
import styles from "./plataforma.module.css";

/** talleres.s-lab.cl from https://talleres.s-lab.cl */
export const hostOf = (url: string) => url.replace(/^https?:\/\//, "").replace(/\/$/, "");

/** The club's address: <subdomain>.s-lab.cl. Lowercases and drops anything
 *  that can't go in a hostname as it is typed; the server validates. */
export function SubdomainInput({ value, onChange, inputRef, invalid, describedBy, hint }: {
  value: string;
  onChange: (v: string) => void;
  inputRef?: React.Ref<HTMLInputElement>;
  invalid?: boolean;
  describedBy?: string;
  hint?: string;
}) {
  return (
    <label className={styles.field}>
      <span className={styles.label}>Dirección *</span>
      <span className={styles.subdomainRow}>
        <input
          ref={inputRef}
          value={value}
          onChange={(e) => onChange(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ""))}
          placeholder="talleres"
          maxLength={63}
          autoCapitalize="none"
          spellCheck={false}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
        />
        <span className={styles.subdomainSuffix}>.{TENANT_BASE ?? "s-lab.cl"}</span>
      </span>
      {hint && <span className={styles.hint}>{hint}</span>}
    </label>
  );
}

export function ClubLogo({ name, url, large = false }: {
  name: string;
  url: string | null;
  large?: boolean;
}) {
  const cls = large ? styles.logoLarge : styles.logo;
  if (url) {
    // eslint-disable-next-line @next/next/no-img-element -- signed storage URL
    return <img src={url} alt="" className={cls} />;
  }
  return (
    <span className={`${cls} ${styles.logoFallback}`} aria-hidden>
      {name.trim().charAt(0).toUpperCase()}
    </span>
  );
}

export type CategoryDraft = { name: string; cohort_year: string; is_senior: boolean };

export function toCategoryIn(c: CategoryDraft): PlatformCategoryIn {
  const year = Number.parseInt(c.cohort_year, 10);
  return {
    name: c.name.trim(),
    cohort_year: Number.isFinite(year) ? year : null,
    is_senior: c.is_senior,
  };
}

/** Editable list of categories for "Nuevo club": name, cohort year (age
 *  groups only) and which one is the first team — at most one. */
export function CategoryRows({ rows, onChange }: {
  rows: CategoryDraft[];
  onChange: (rows: CategoryDraft[]) => void;
}) {
  const set = (i: number, patch: Partial<CategoryDraft>) => {
    onChange(rows.map((r, j) => {
      if (j === i) return { ...r, ...patch };
      // One first team per club.
      return patch.is_senior ? { ...r, is_senior: false } : r;
    }));
  };
  return (
    <>
      {rows.map((r, i) => (
        <div key={i} className={styles.catRow}>
          <label className={styles.field}>
            {i === 0 && <span className={styles.label}>Nombre</span>}
            <input
              value={r.name}
              onChange={(e) => set(i, { name: e.target.value })}
              placeholder="Ej: Serie 2012"
              aria-label={`Nombre de la categoría ${i + 1}`}
            />
          </label>
          <label className={styles.field}>
            {i === 0 && <span className={styles.label}>Año cohorte</span>}
            <input
              inputMode="numeric"
              value={r.cohort_year}
              onChange={(e) => set(i, { cohort_year: e.target.value.replace(/\D/g, "").slice(0, 4) })}
              placeholder="Ej: 2012"
              aria-label={`Año de nacimiento de la categoría ${i + 1}`}
            />
          </label>
          <label className={styles.inlineCheck}>
            <input
              type="checkbox"
              checked={r.is_senior}
              onChange={(e) => set(i, { is_senior: e.target.checked })}
            />
            Primer equipo
          </label>
          <button
            type="button"
            className={styles.iconBtn}
            onClick={() => onChange(rows.filter((_, j) => j !== i))}
            aria-label={`Quitar la categoría ${i + 1}`}
            title="Quitar"
          >
            ✕
          </button>
        </div>
      ))}
      <button
        type="button"
        className={styles.linkBtn}
        onClick={() => onChange([...rows, { name: "", cohort_year: "", is_senior: false }])}
      >
        + Agregar categoría
      </button>
    </>
  );
}

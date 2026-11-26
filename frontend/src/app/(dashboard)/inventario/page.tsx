"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Download, Package } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import { useCategoryContext } from "@/context/CategoryContext";
import styles from "./page.module.css";

/** Inventario de consumo: cuánto se entregó en el período.
 *
 *  Hoy sólo Medicinas (desde Medicación: "Cantidad entregada" + "Presentación").
 *  Suplementos se suma cuando Nutrición comparta su planilla. Filtros en la URL
 *  (?tab=&desde=&hasta=&jugador=) para que se pueda volver o compartir.
 *  Backend: api/inventory.py.
 */

interface Item {
  medicamento: string;
  presentacion: string;
  wada: string | null;
  cantidad: number | null;
  prescripciones: number;
  sin_cantidad: number;
  jugadores: number;
}
interface PorJugador { player_id: string; nombre: string; prescripciones: number; unidades: number }
interface Data {
  desde: string;
  hasta: string;
  items: Item[];
  por_jugador: PorJugador[];
  total: { prescripciones: number; con_cantidad: number; sin_cantidad: number };
  jugadores: { id: string; nombre: string }[];
}

const TABS = [
  { id: "medicinas", label: "Medicinas" },
  { id: "suplementos", label: "Suplementos" },
] as const;
type Tab = (typeof TABS)[number]["id"];

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

const WADA: Record<string, { cls: string; label: string }> = {
  PROHIBIDO: { cls: "danger", label: "Prohibido" },
  CONDICIONAL: { cls: "warn", label: "Condicional" },
  PERMITIDO: { cls: "ok", label: "Permitido" },
};

function fmt(n: number | null): string {
  if (n == null) return "—";
  return Number.isInteger(n) ? String(n) : n.toLocaleString("es-CL", { maximumFractionDigits: 2 });
}

function downloadCsv(name: string, header: string[], rows: (string | number | null)[][]) {
  const esc = (v: string | number | null) => {
    const s = v == null ? "" : String(v);
    return /[;"\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const body = "﻿" + [header, ...rows].map((r) => r.map(esc).join(";")).join("\n");
  const url = URL.createObjectURL(new Blob([body], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

function InventarioInner() {
  const { categoryId, categories } = useCategoryContext();
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();

  // Fijo al montar (react-hooks/purity: nada de Date.now() en el render).
  const [now] = useState(() => Date.now());
  const hoy = iso(new Date(now));
  const hace30 = iso(new Date(now - 29 * 86400000));
  const desde = sp.get("desde") || hace30;
  const hasta = sp.get("hasta") || hoy;
  const jugador = sp.get("jugador") || "";
  const tab: Tab = sp.get("tab") === "suplementos" ? "suplementos" : "medicinas";

  const setUrl = useCallback((patch: Record<string, string>) => {
    const qs = new URLSearchParams(sp.toString());
    for (const [k, v] of Object.entries(patch)) { if (v) qs.set(k, v); else qs.delete(k); }
    router.replace(`${pathname}?${qs}`, { scroll: false });
  }, [sp, router, pathname]);

  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!categoryId) return;
    let cancelled = false;
    const qs = new URLSearchParams({ category_id: categoryId, desde, hasta });
    if (jugador) qs.set("jugador", jugador);
    Promise.resolve().then(() => { if (!cancelled) setLoading(true); });
    api<Data>(`/inventario/medicinas?${qs}`)
      .then((d) => { if (!cancelled) { setData(d); setError(null); } })
      .catch((e) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "No se pudo cargar el inventario."); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [categoryId, desde, hasta, jugador]);

  const categoryName = categories.find((c) => c.id === categoryId)?.name ?? "";
  const preset = (days: number) => setUrl({ desde: iso(new Date(now - (days - 1) * 86400000)), hasta: hoy });

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <h1 className={styles.h1}><Package size={20} aria-hidden="true" /> Inventario</h1>
        <p className={styles.sub}>
          Lo entregado en el período{categoryName ? ` · ${categoryName}` : ""}. Mostrando la categoría elegida arriba.
        </p>
      </header>

      <div className={styles.tabs} role="tablist" aria-label="Inventario">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            className={tab === t.id ? `${styles.tab} ${styles.tabOn}` : styles.tab}
            onClick={() => setUrl({ tab: t.id === "medicinas" ? "" : t.id })}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "suplementos" ? (
        <section className={styles.card}>
          <h2 className={styles.cardTitle}>Suplementos</h2>
          <p className={styles.empty}>Sin datos.</p>
          <p className={styles.muted}>
            Aparecerán aquí cuando Nutrición registre la suplementación de los jugadores.
          </p>
        </section>
      ) : (
      <>

      <div className={styles.filters}>
        <label className={styles.field}>
          <span>Desde</span>
          <input type="date" value={desde} max={hasta} onChange={(e) => setUrl({ desde: e.target.value })} />
        </label>
        <label className={styles.field}>
          <span>Hasta</span>
          <input type="date" value={hasta} min={desde} max={hoy} onChange={(e) => setUrl({ hasta: e.target.value })} />
        </label>
        <label className={styles.field}>
          <span>Jugador</span>
          <select value={jugador} onChange={(e) => setUrl({ jugador: e.target.value })}>
            <option value="">Todos</option>
            {(data?.jugadores ?? []).map((j) => <option key={j.id} value={j.id}>{j.nombre}</option>)}
          </select>
        </label>
        <div className={styles.presets} role="group" aria-label="Períodos rápidos">
          {[7, 30, 90].map((d) => (
            <button key={d} type="button" className={styles.preset} onClick={() => preset(d)}>{d} días</button>
          ))}
        </div>
      </div>

      {error && <div className={styles.error} role="alert">{error}</div>}
      {!data && !error && <div className={styles.muted}>Cargando…</div>}

      {data && (
        <>
          <div className={styles.tiles} aria-busy={loading}>
            <div className={styles.tile}>
              <span className={styles.tileValue}>{data.total.prescripciones}</span>
              <span className={styles.tileLabel}>prescripciones</span>
            </div>
            <div className={styles.tile}>
              <span className={styles.tileValue}>{data.items.length}</span>
              <span className={styles.tileLabel}>medicamentos distintos</span>
            </div>
            <div className={styles.tile}>
              <span className={styles.tileValue}>{data.por_jugador.length}</span>
              <span className={styles.tileLabel}>jugadores</span>
            </div>
          </div>

          {data.total.sin_cantidad > 0 && (
            <p className={styles.note}>
              {data.total.sin_cantidad} de {data.total.prescripciones} prescripciones no tienen cantidad
              registrada (se cargaron antes de que existiera el campo, o se dejó vacío). Se cuentan como
              prescripciones, no como cero.
            </p>
          )}

          <section className={styles.card}>
            <div className={styles.cardHead}>
              <h2 className={styles.cardTitle}>Por medicamento</h2>
              {data.items.length > 0 && (
                <button
                  type="button"
                  className={styles.csvBtn}
                  onClick={() => downloadCsv(`inventario-medicinas-${data.desde}-${data.hasta}.csv`,
                    ["Medicamento", "Presentación", "Cantidad entregada", "Prescripciones", "Sin cantidad", "Jugadores", "WADA"],
                    data.items.map((i) => [i.medicamento, i.presentacion, i.cantidad, i.prescripciones, i.sin_cantidad, i.jugadores, i.wada]))}
                >
                  <Download size={14} aria-hidden="true" /> CSV
                </button>
              )}
            </div>
            {data.items.length === 0 ? (
              <p className={styles.muted}>No se entregaron medicinas en este período.</p>
            ) : (
              <div className={styles.tableWrap}>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th scope="col">Medicamento</th>
                      <th scope="col">Presentación</th>
                      <th scope="col" className={styles.num}>Cantidad</th>
                      <th scope="col" className={styles.num}>Prescripciones</th>
                      <th scope="col" className={styles.num}>Jugadores</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((i) => {
                      const w = i.wada ? WADA[i.wada] : undefined;
                      return (
                        <tr key={`${i.medicamento}|${i.presentacion}`}>
                          <td>
                            {w && <span className={`${styles.dot} ${styles[w.cls]}`} aria-hidden="true" />}
                            {i.medicamento}
                            {w && w.cls !== "ok" && <span className={`${styles.wada} ${styles[w.cls]}`}>{w.label}</span>}
                          </td>
                          <td>{i.presentacion || <span className={styles.muted}>sin cantidad</span>}</td>
                          <td className={styles.num}>{fmt(i.cantidad)}</td>
                          <td className={styles.num}>
                            {i.prescripciones}
                            {i.sin_cantidad > 0 && i.cantidad != null && (
                              <span className={styles.muted}> ({i.sin_cantidad} sin cant.)</span>
                            )}
                          </td>
                          <td className={styles.num}>{i.jugadores}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {data.por_jugador.length > 0 && (
            <section className={styles.card}>
              <h2 className={styles.cardTitle}>Por jugador</h2>
              <div className={styles.tableWrap}>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th scope="col">Jugador</th>
                      <th scope="col" className={styles.num}>Prescripciones</th>
                      <th scope="col" className={styles.num}>Unidades entregadas</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.por_jugador.map((p) => (
                      <tr key={p.player_id}>
                        <td>
                          <button type="button" className={styles.linkBtn} onClick={() => setUrl({ jugador: p.player_id })}>
                            {p.nombre}
                          </button>
                        </td>
                        <td className={styles.num}>{p.prescripciones}</td>
                        <td className={styles.num}>{fmt(p.unidades)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}
      </>
      )}
    </div>
  );
}

/** useSearchParams needs a Suspense boundary for the production build. */
export default function InventarioPage() {
  return <Suspense fallback={null}><InventarioInner /></Suspense>;
}

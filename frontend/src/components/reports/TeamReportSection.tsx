"use client";

import React, { useState } from "react";
import { ArrowLeft, ArrowRight, Pencil, Trash2 } from "lucide-react";

import type { TeamReportSection as TeamReportSectionType, TeamReportWidget } from "@/lib/types";
import WidgetPeriod, { type WidgetPeriodConfig } from "@/components/dashboards/WidgetPeriod";
import { useConfirm } from "@/components/ui/ConfirmDialog/ConfirmDialog";
import { useToast } from "@/components/ui/Toast/Toast";
import { ApiError } from "@/lib/api";
import { SPAN_PRESETS, deleteWidget, reorderWidgets, updateWidget } from "@/lib/panelBuilder";
import { renderTeamWidget } from "./widgets";
import styles from "./TeamReportSection.module.css";

interface Props {
  section: TeamReportSectionType;
  /** Edit mode surfaces per-widget arrange controls (§2.c). */
  editMode?: boolean;
  /** Called after a successful arrange mutation so the page can refetch. */
  onChanged?: () => void;
  /** Open the edit modal for a widget (§5) — owned by the page. */
  onEditWidget?: (widgetId: string) => void;
  /** Filtro de fechas propio de cada gráfico (ver WidgetPeriod). */
  period?: WidgetPeriodConfig<TeamReportWidget>;
}

export default function TeamReportSection({ section, editMode = false, onChanged, onEditWidget, period }: Props) {
  const [collapsed, setCollapsed] = useState(section.default_collapsed);
  const [busy, setBusy] = useState(false);
  const { confirm } = useConfirm();
  const { toast } = useToast();

  const showHeader = section.title.length > 0;
  // Never collapse while editing — the controls must stay reachable.
  const canCollapse = section.is_collapsible && showHeader && !editMode;
  const widgets = section.widgets;

  async function run(fn: () => Promise<unknown>, okMsg: string) {
    if (busy) return;
    setBusy(true);
    try {
      await fn();
      toast.success(okMsg);
      onChanged?.();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "No se pudo aplicar el cambio.");
    } finally {
      setBusy(false);
    }
  }

  function move(index: number, dir: -1 | 1) {
    const next = index + dir;
    if (next < 0 || next >= widgets.length) return;
    const ids = widgets.map((w) => w.id);
    [ids[index], ids[next]] = [ids[next], ids[index]];
    run(() => reorderWidgets(ids), "Orden actualizado.");
  }

  function resize(id: string, span: number) {
    run(() => updateWidget(id, { column_span: span }), "Tamaño actualizado.");
  }

  async function remove(id: string, title: string) {
    const ok = await confirm({
      title: "Quitar gráfico",
      message: `¿Quitar "${title}" del panel? Puedes volver a agregarlo después.`,
      confirmLabel: "Quitar",
      variant: "danger",
    });
    if (ok) run(() => deleteWidget(id), "Gráfico quitado.");
  }

  return (
    <section className={styles.section}>
      {showHeader && (
        <header
          className={`${styles.header} ${canCollapse ? styles.clickable : ""}`}
          onClick={canCollapse ? () => setCollapsed((c) => !c) : undefined}
          role={canCollapse ? "button" : undefined}
          tabIndex={canCollapse ? 0 : undefined}
          onKeyDown={
            canCollapse
              ? (e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setCollapsed((c) => !c);
                  }
                }
              : undefined
          }
        >
          <h3 className={styles.title}>{section.title}</h3>
          {canCollapse && (
            <span className={styles.chevron} aria-hidden>
              {collapsed ? "▾" : "▴"}
            </span>
          )}
        </header>
      )}

      {!collapsed && (
        <div className={styles.grid}>
          {widgets.map((widget, index) => (
            <div
              key={widget.id}
              className={`${styles.cell} ${editMode ? styles.cellEditing : ""}`}
              style={
                {
                  "--col-span": widget.column_span,
                  // Tablet rule: max 2 widgets per row. ≤6 stays 6 (pair),
                  // >6 promotes to 12 (full row). Mobile overrides to 12 in CSS.
                  "--tablet-col-span": widget.column_span <= 6 ? 6 : 12,
                } as React.CSSProperties
              }
            >
              {editMode && (
                <div className={styles.editBar}>
                  <div className={styles.editGroup}>
                    <button
                      type="button" className={styles.editBtn}
                      disabled={busy || index === 0}
                      onClick={() => move(index, -1)}
                      aria-label="Mover a la izquierda" title="Mover a la izquierda"
                    >
                      <ArrowLeft size={15} />
                    </button>
                    <button
                      type="button" className={styles.editBtn}
                      disabled={busy || index === widgets.length - 1}
                      onClick={() => move(index, 1)}
                      aria-label="Mover a la derecha" title="Mover a la derecha"
                    >
                      <ArrowRight size={15} />
                    </button>
                  </div>
                  <div className={styles.editGroup} role="group" aria-label="Tamaño">
                    {SPAN_PRESETS.map((p) => (
                      <button
                        key={p.value} type="button"
                        className={widget.column_span === p.value ? styles.spanOn : styles.spanBtn}
                        disabled={busy} onClick={() => resize(widget.id, p.value)}
                        title={`Ancho: ${p.label}`}
                      >
                        {p.label}
                      </button>
                    ))}
                  </div>
                  {onEditWidget && (
                    <button
                      type="button" className={styles.editIconBtn} disabled={busy}
                      onClick={() => onEditWidget(widget.id)}
                      aria-label="Editar gráfico" title="Editar"
                    >
                      <Pencil size={15} />
                    </button>
                  )}
                  <button
                    type="button" className={styles.removeBtn} disabled={busy}
                    onClick={() => remove(widget.id, widget.title)}
                    aria-label="Quitar gráfico" title="Quitar"
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              )}
              <WidgetPeriod widget={widget} config={period}>
                {(w) => renderTeamWidget(w)}
              </WidgetPeriod>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

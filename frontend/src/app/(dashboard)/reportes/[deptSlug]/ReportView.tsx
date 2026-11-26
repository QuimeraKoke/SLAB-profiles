"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import DownloadExcelButton from "@/components/reports/DownloadExcelButton";
import ReportDownloadDialog from "@/components/reports/ReportDownloadDialog/ReportDownloadDialog";
import MatchSelector from "@/components/reports/MatchSelector";
import MdFilter from "@/components/common/MdFilter";
import MatchMultiSelector from "@/components/reports/MatchMultiSelector";
import ReportFilters, { defaultFilters, groupPlayersByPosition } from "@/components/reports/ReportFilters";
import { lastDaysRange } from "@/components/common/DateRangeControl";
import type { ReportFiltersValue } from "@/components/reports/ReportFilters";
import TeamReportDashboard from "@/components/reports/TeamReportDashboard";
import LayoutManager, { TEAM_LAYOUTS_CHANGED } from "@/components/reports/LayoutManager";
import AddWidgetModal from "@/components/reports/AddWidgetModal";
import ForecastAccuracyCard from "@/components/reports/ForecastAccuracyCard";
import DashboardAssistant from "@/components/reports/DashboardAssistant";
import { useBreadcrumbLabel } from "@/components/layout/Breadcrumbs";
import { api, ApiError } from "@/lib/api";
import { usePermission } from "@/lib/permissions";
import { useAuth } from "@/context/AuthContext";
import { useCategoryContext } from "@/context/CategoryContext";
import type {
  Department,
  PlayerSummary,
  Position,
  TeamLayoutRef,
  TeamMatchSelectorConfig,
  TeamReportResponse,
} from "@/lib/types";
import styles from "./page.module.css";

/**
 * The department's team report — shared by `/reportes/<dept>` (its default
 * layout) and `/reportes/<dept>/<layout>` (one of several). A department with
 * one layout looks exactly as before; with several, the sidebar lists them
 * and this view shows the one in the URL.
 */
/** Gráficos de equipo que muestran el ESTADO ACTUAL (no un período): no
 *  llevan filtro de fechas propio. */
const TEAM_CURRENT_STATE: ReadonlySet<string> = new Set([
  "team_status_counts", "team_active_records", "team_alerts", "team_goal_progress",
]);

export default function ReportView({ deptSlug, layoutSlug }: { deptSlug: string; layoutSlug?: string }) {
  const { membership } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { categoryId, loading: categoryLoading } = useCategoryContext();
  const setBreadcrumbLabel = useBreadcrumbLabel();

  const matchFromUrl = searchParams.get("match_id") ?? "";
  // Preserve null vs "" so we can tell "first load (param absent)" apart
  // from "user explicitly cleared (param present, empty)". The required-
  // mode auto-pick only fires on the former.
  const matchIdsParam = searchParams.get("match_ids");
  // "Tipo de día" chips (MD-4, MD…) — URL-held, read by the GPS widgets.
  const mdParam = searchParams.get("md") ?? "";

  const [department, setDepartment] = useState<Department | null>(null);
  const [positions, setPositions] = useState<Position[]>([]);
  const [players, setPlayers] = useState<PlayerSummary[]>([]);
  // Team-tab filters.
  const [filters, setFilters] = useState<ReportFiltersValue>(() => defaultFilters());
  // Until the user picks a period, each layout opens on its own default
  // (`default_period_days`, e.g. a year for Físico › Evaluaciones; 30 days
  // otherwise). Once they pick one, it sticks across layouts.
  const periodPicked = useRef(false);
  const changeFilters = (next: ReportFiltersValue) => {
    if (next.date.from !== filters.date.from || next.date.to !== filters.date.to) {
      periodPicked.current = true;
    }
    setFilters(next);
  };
  const [reportQuery, setReportQuery] = useState("");
  const [layout, setLayout] = useState<TeamReportResponse["layout"] | null>(null);
  const [layoutFetched, setLayoutFetched] = useState(false);
  const [layouts, setLayouts] = useState<TeamLayoutRef[]>([]);
  const [error, setError] = useState<string | null>(null);
  // Bumped after a chart is promoted, so the layout refetches and shows it.
  const [reloadKey, setReloadKey] = useState(0);
  const [editMode, setEditMode] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [editWidgetId, setEditWidgetId] = useState<string | null>(null);
  const canEditPanel = usePermission("dashboards.change_teamreportwidget");

  const basePath = `/reportes/${deptSlug}${layoutSlug ? `/${layoutSlug}` : ""}`;

  const updateUrl = (next: {
    match?: string | null;
    matchIds?: string[] | null;
  }) => {
    const sp = new URLSearchParams(searchParams.toString());
    if (next.match !== undefined) {
      if (next.match) sp.set("match_id", next.match);
      else sp.delete("match_id");
    }
    if (next.matchIds !== undefined) {
      if (next.matchIds === null) {
        // Programmatic reset (e.g. switching layouts). Remove the param
        // so the next load triggers the required-mode auto-pick.
        sp.delete("match_ids");
      } else if (next.matchIds.length > 0) {
        sp.set("match_ids", next.matchIds.join(","));
      } else {
        // Empty array = user clicked Limpiar. Keep the param present
        // (as `match_ids=`) so the backend can tell "explicit empty"
        // apart from "first load, no selection yet".
        sp.set("match_ids", "");
      }
    }
    router.replace(`${basePath}?${sp.toString()}`);
  };

  // Step 1: resolve the department + the positions the user can filter by.
  useEffect(() => {
    if (!membership) return;
    let cancelled = false;
    Promise.all([
      api<Department[]>(`/clubs/${membership.club.id}/departments`),
      api<Position[]>(`/clubs/${membership.club.id}/positions`),
    ])
      .then(([depts, poss]) => {
        if (cancelled) return;
        const dept = depts.find((d) => d.slug === deptSlug) ?? null;
        setDepartment(dept);
        setPositions(
          [...poss].sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name)),
        );
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : "Error al cargar el reporte");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [membership, deptSlug]);

  // NAV-15: register the real department name so the breadcrumb shows
  // "Físico" (accented) rather than the capitalized slug "Fisico".
  useEffect(() => {
    if (department) setBreadcrumbLabel(deptSlug, department.name);
  }, [department, deptSlug, setBreadcrumbLabel]);
  // ...and the layout's name for its own segment: Dashboard › Médico › Lesiones.
  useEffect(() => {
    if (layoutSlug && layout?.slug === layoutSlug) setBreadcrumbLabel(layoutSlug, layout.name);
  }, [layout, layoutSlug, setBreadcrumbLabel]);

  // Step 1b: roster for the position/player filter + the "Ver perfil"
  // drill-down picker.
  useEffect(() => {
    if (!categoryId) return;
    let cancelled = false;
    api<PlayerSummary[]>(`/players?category_id=${categoryId}`)
      .then((data) => {
        if (cancelled) return;
        setPlayers(data);
        setFilters((prev) => ({ ...prev, playerIds: [] }));
      })
      .catch(() => {
        // Non-fatal.
      });
    return () => {
      cancelled = true;
    };
  }, [categoryId]);

  // Step 2: fetch the team-view layout. Only matters when on Plantel tab,
  // but we fetch eagerly so switching back is instant.
  useEffect(() => {
    if (!department || categoryLoading || !categoryId) return;
    let cancelled = false;
    const params = new URLSearchParams({ category_id: categoryId });
    if (filters.positionId) params.set("position_id", filters.positionId);
    if (filters.playerIds.length > 0) {
      params.set("player_ids", filters.playerIds.join(","));
    }
    // Home-only view when the user unchecks "Incluir convocados". Default
    // (true) is the backend default, so only send it when opting out.
    if (!filters.includeSecondary) params.set("include_secondary", "false");
    // When the layout exposes a match selector, the chosen match scopes
    // time — sending date_from/to in addition would just confuse the
    // resolver. We still send them on the first request (before layout
    // is loaded) because we don't yet know whether the layout uses match
    // selection; the backend ignores the dates for match-scoped widgets.
    // A "gps_days" layout keeps the period: only its match widgets read the day.
    const skipDates = layout?.match_selector?.enabled === true
      && layout.match_selector.source !== "gps_days";
    if (!skipDates && filters.date.from) params.set("date_from", filters.date.from);
    if (!skipDates && filters.date.to) params.set("date_to", filters.date.to);
    if (matchFromUrl) params.set("match_id", matchFromUrl);
    // matchIdsParam preserves null vs "" — only suppress the param when
    // it's null (URL doesn't carry it). An explicit empty value means
    // "user clicked Limpiar"; the backend needs to see that to skip the
    // required-mode auto-fill, so we still send it.
    if (matchIdsParam !== null) params.set("match_ids", matchIdsParam);
    if (layoutSlug) params.set("layout", layoutSlug);
    if (mdParam) params.set("md", mdParam);
    api<TeamReportResponse>(`/reports/${department.slug}?${params}`)
      .then((data) => {
        if (cancelled) return;
        // Los filtros con que se pidió el reporte: base para el período propio
        // de cada gráfico (y su resetKey: si cambian, cada gráfico vuelve al
        // período del reporte).
        setReportQuery(params.toString());
        setLayout(data.layout);
        setLayouts(data.layouts ?? []);
        setLayoutFetched(true);
        setError(null);
        if (!periodPicked.current) {
          const want = lastDaysRange(data.layout?.default_period_days ?? 30);
          // Comparing the dates (not the preset) can't loop on a "custom" N.
          if (want.date.from !== filters.date.from) {
            setFilters((prev) => ({ ...prev, preset: want.preset, date: want.date }));
          }
        }
        // Required-mode auto-pick: if the backend selected match(es) for
        // us (URL was empty), reflect it in the URL so deep-linking +
        // the picker's value stay coherent.
        const sel = data.layout?.match_selector;
        const mode = sel?.mode ?? "single";
        if (sel?.enabled) {
          if (mode === "single" && sel.selected_id && sel.selected_id !== matchFromUrl) {
            updateUrl({ match: sel.selected_id });
          } else if (
            mode === "multi"
            && Array.isArray(sel.selected_ids)
            && sel.selected_ids.length > 0
            && matchIdsParam === null  // only on first load (param absent)
          ) {
            updateUrl({ matchIds: sel.selected_ids });
          }
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : "Error al cargar el reporte");
          setLayout(null);
          setLayoutFetched(true);
        }
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [department, categoryId, categoryLoading, filters, matchFromUrl, matchIdsParam, reloadKey, layoutSlug, mdParam]);

  // After a layout is created, renamed, reordered or deleted: refetch, tell
  // the sidebar (its submenu lists them) and go where the change points.
  const onLayoutsChanged = useCallback((goTo?: string | null) => {
    window.dispatchEvent(new Event(TEAM_LAYOUTS_CHANGED));
    if (goTo !== undefined) {
      router.push(goTo ? `/reportes/${deptSlug}/${goTo}` : `/reportes/${deptSlug}`);
    } else {
      setReloadKey((k) => k + 1);
    }
  }, [deptSlug, router]);

  if (!department) {
    return (
      <div className={styles.container}>
        <div className={styles.muted}>
          {error ? <span className={styles.error}>{error}</span> : "Cargando…"}
        </div>
      </div>
    );
  }

  return (
    <div className={styles.container}>
      <header className={styles.header}>
        <div className={styles.titles}>
          <span className={styles.eyebrow}>Reporte por departamento</span>
          <h1 className={styles.title}>
            {department.name}
            {/* Only when the department has several: with one, the name of
                its layout ("General") adds nothing. */}
            {layout && layouts.length > 1 && (
              <span className={styles.layoutName}> · {layout.name}</span>
            )}
          </h1>
        </div>
        <div className={styles.toolbar}>
          <div className={styles.group}>
            <span className={styles.groupTitle}>Filtros</span>
            <ReportFilters
              positions={positions}
              players={players}
              value={filters}
              onChange={changeFilters}
              hideDateRange={layout?.match_selector?.enabled === true
                && layout.match_selector.source !== "gps_days"}
            />
          </div>
          <div className={styles.group}>
            <span className={styles.groupTitle}>Acciones</span>
            <div className={styles.actionZone}>
              {/* NAV-04: the dashboard is squad-only (no "Por jugador" tab). This
                  picker is a drill-down jump — choosing a player opens their
                  department profile, the canonical per-player surface. */}
              <PlayerPicker
                players={players}
                onJump={(id) => router.push(`/perfil/${id}?tab=${department.slug}`)}
              />
              {layout && categoryId && (
              <DownloadExcelButton
                deptSlug={department.slug}
                sections={layout.sections}
                meta={{
                  departmentName: department.name,
                  categoryName: layout.category.label,
                  filters: {
                    positionLabel: filterPositionLabel(filters.positionId, positions),
                    playerNames: filterPlayerNames(filters.playerIds, players),
                    dateFrom: filters.date.from,
                    dateTo: filters.date.to,
                  },
                }}
              />
            )}
            {layout && categoryId && (
              <ReportDownloadDialog
                title={`Informe de ${department.name}${layouts.length > 1 ? ` · ${layout.name}` : ""}`}
                fixedPeriod={{
                  label: periodLabel(filters.date.from, filters.date.to, layout.match_selector),
                  dateFrom: filters.date.from,
                  dateTo: filters.date.to,
                }}
                endpoint={({ formato }) =>
                  `/reports/${department.slug}/team.docx?${teamDocxQuery(categoryId, filters, layout.match_selector)}`
                  + `${layout.slug ? `&layout=${encodeURIComponent(layout.slug)}` : ""}&formato=${formato}`}
                // Nombre de ARCHIVO: el guardado, no la etiqueta. "Serie 2014 — Sub 12"
                // metería espacios y una raya en el nombre del archivo.
                filename={(formato) =>
                  `informe-${formato}-${department.slug}${layouts.length > 1 ? `-${layout.slug}` : ""}-${layout.category.name}.docx`.replace(/\s+/g, "_")}
              />
            )}
            {editMode && categoryId && (
              <button
                type="button"
                className={styles.editToggle}
                onClick={() => setAddOpen(true)}
              >
                + Agregar gráfico
              </button>
            )}
            {layout && canEditPanel && (
              <button
                type="button"
                className={editMode ? styles.editOn : styles.editToggle}
                onClick={() => setEditMode((e) => !e)}
              >
                {editMode ? "Listo" : "Editar panel"}
              </button>
            )}
            </div>
          </div>
        </div>
      </header>

      {error && <div className={styles.error}>{error}</div>}

      {categoryId && (
        <DashboardAssistant
          categoryId={categoryId}
          departmentSlug={department.slug}
          departmentName={department.name}
          filters={{
            positionId: filters.positionId,
            playerIds: filters.playerIds,
            dateFrom: filters.date.from,
            dateTo: filters.date.to,
          }}
          layoutId={layout?.id}
          onPromoted={() => setReloadKey((k) => k + 1)}
        />
      )}

      {editMode && categoryId && layouts.length > 0 && (
        <LayoutManager
          deptSlug={department.slug}
          departmentName={department.name}
          categoryId={categoryId}
          layouts={layouts}
          currentSlug={layout?.slug ?? null}
          onChanged={onLayoutsChanged}
        />
      )}

      {!layoutFetched && !error && (
        <div className={styles.muted}>Cargando reporte…</div>
      )}
      {layout?.match_selector?.enabled && (
        layout.match_selector.mode === "multi" ? (
          <MatchMultiSelector
            config={layout.match_selector}
            onChange={(ids) => updateUrl({ matchIds: ids })}
          />
        ) : (
          <MatchSelector
            config={layout.match_selector}
            onChange={(id) => updateUrl({ match: id || null })}
          />
        )
      )}
      <MdFilter config={layout?.md_filter} />
      {department.slug === "medico" && categoryId && (
        <ForecastAccuracyCard
          deptSlug={department.slug}
          categoryId={categoryId}
          dateFrom={filters.date.from}
          dateTo={filters.date.to}
        />
      )}
      {layout ? (
        <TeamReportDashboard
          sections={layout.sections}
          period={{
            baseLabel: "Período del reporte",
            resetKey: reportQuery,
            skipChartTypes: TEAM_CURRENT_STATE,
            fetchOne: async (widgetId, dateFrom, dateTo) => {
              const sp = new URLSearchParams(reportQuery);
              sp.set("widget", widgetId);
              sp.set("date_from", dateFrom);
              sp.set("date_to", dateTo);
              const data = await api<TeamReportResponse>(`/reports/${department.slug}?${sp}`);
              for (const sec of data.layout?.sections ?? []) {
                const w = sec.widgets.find((x) => x.id === widgetId);
                if (w) return w;
              }
              return null;
            },
          }}
          editMode={editMode}
          onChanged={() => setReloadKey((k) => k + 1)}
          onEditWidget={(id) => { setEditWidgetId(id); setAddOpen(true); }}
        />
      ) : layoutFetched && !error && layoutSlug && layouts.length > 0 ? (
        // A slug that no longer exists (renamed, deleted, mistyped): say so
        // and offer the department's default instead of an empty page.
        <div className={styles.placeholder}>
          <h3 className={styles.placeholderTitle}>Esta vista no existe</h3>
          <p className={styles.placeholderBody}>
            «{layoutSlug}» no es una vista de {department.name} en esta categoría.{" "}
            <a href={`/reportes/${deptSlug}`}>Ir a {layouts[0].name}</a>
          </p>
        </div>
      ) : (
        layoutFetched && !error && <Placeholder departmentName={department.name} />
      )}

      {categoryId && (
        <AddWidgetModal
          open={addOpen}
          deptSlug={department.slug}
          categoryId={categoryId}
          editWidgetId={editWidgetId}
          layoutId={layout?.id}
          onClose={() => { setAddOpen(false); setEditWidgetId(null); }}
          onAdded={() => setReloadKey((k) => k + 1)}
        />
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------

interface PlayerPickerProps {
  players: PlayerSummary[];
  onJump: (id: string) => void;
}

/** NAV-04 drill-down: a compact picker that jumps to a player's department
 *  profile (the canonical per-player surface). It's a navigation, not a
 *  selection — the value stays empty and resets after navigating. */
function PlayerPicker({ players, onJump }: PlayerPickerProps) {
  return (
    <select
      className={styles.profileSelect}
      aria-label="Ver perfil de un jugador"
      value=""
      onChange={(e) => {
        if (e.target.value) onJump(e.target.value);
      }}
    >
      <option value="">— ver perfil de un jugador —</option>
      {groupPlayersByPosition(players).map((g) => (
        <optgroup key={g.key} label={g.label}>
          {g.players.map((p) => (
            <option key={p.id} value={p.id}>
              {p.first_name} {p.last_name}
            </option>
          ))}
        </optgroup>
      ))}
    </select>
  );
}

function filterPositionLabel(positionId: string, positions: Position[]): string {
  if (!positionId) return "Todas";
  const p = positions.find((x) => x.id === positionId);
  return p ? p.name : "Todas";
}

function filterPlayerNames(playerIds: string[], players: PlayerSummary[]): string[] {
  if (playerIds.length === 0) return [];
  const byId = new Map(players.map((p) => [p.id, `${p.first_name} ${p.last_name}`]));
  return playerIds.map((id) => byId.get(id) ?? id);
}

/** Query string for the team Word report endpoint — mirrors the current
 *  on-screen filters so the .docx matches what the user is looking at,
 *  including the match (or match day) a match layout has chosen. */
function teamDocxQuery(
  categoryId: string,
  filters: ReportFiltersValue,
  selector?: TeamMatchSelectorConfig,
): string {
  const sp = new URLSearchParams({ category_id: categoryId });
  if (filters.positionId) sp.set("position_id", filters.positionId);
  if (filters.playerIds.length > 0) sp.set("player_ids", filters.playerIds.join(","));
  if (filters.date.from) sp.set("date_from", filters.date.from);
  if (filters.date.to) sp.set("date_to", filters.date.to);
  if (selector?.enabled) {
    if (selector.mode === "multi" && selector.selected_ids?.length) {
      sp.set("match_ids", selector.selected_ids.join(","));
    } else if (selector.selected_id) {
      sp.set("match_id", selector.selected_id);
    }
  }
  return sp.toString();
}

function fmtDate(iso: string): string {
  const [y, m, d] = iso.split("-");
  return y && m && d ? `${d}/${m}/${y}` : iso;
}

/** What the team report will cover, in words, for the download dialog. */
function periodLabel(from: string, to: string, selector?: TeamMatchSelectorConfig): string {
  const periodo = from && to ? `${fmtDate(from)} – ${fmtDate(to)}` : "Últimos 30 días";
  if (!selector?.enabled) return periodo;
  if (selector.source === "gps_days") {
    return selector.selected_id
      ? `Partido del ${fmtDate(selector.selected_id)} · evolución ${periodo}` : periodo;
  }
  if (selector.mode === "multi") {
    const n = selector.selected_ids?.length ?? 0;
    return n ? `${n} partido(s) seleccionado(s)` : periodo;
  }
  const m = selector.options.find((o) => o.id === selector.selected_id);
  return m ? `Partido: ${m.title}` : periodo;
}

function Placeholder({ departmentName }: { departmentName: string }) {
  return (
    <div className={styles.placeholder}>
      <h3 className={styles.placeholderTitle}>Sin reporte configurado</h3>
      <p className={styles.placeholderBody}>
        Aún no hay un layout activo para <strong>{departmentName}</strong> en
        esta categoría. Un administrador puede crear uno desde
        {" "}
        <code>Dashboards → Team Report Layouts</code> en el panel de
        administración: agrega secciones, agrega widgets y elige los
        indicadores agregados a mostrar.
      </p>
    </div>
  );
}

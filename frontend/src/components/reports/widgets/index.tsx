"use client";

import React from "react";

import DualAxisBarLine from "@/components/dashboards/widgets/DualAxisBarLine";
import KpiCard from "@/components/dashboards/widgets/KpiCard";
import SessionLog from "@/components/dashboards/widgets/SessionLog";
import type { DashboardWidget, TeamReportWidget } from "@/lib/types";
import TeamActiveRecords from "./TeamActiveRecords";
import TeamActivityCoverage from "./TeamActivityCoverage";
import TeamActivityLog from "./TeamActivityLog";
import TeamAlerts from "./TeamAlerts";
import TeamDailyGroupedBars from "./TeamDailyGroupedBars";
import TeamBoxplot from "./TeamBoxplot";
import TeamDistribution from "./TeamDistribution";
import TeamGauge from "./TeamGauge";
import TeamGoalProgress from "./TeamGoalProgress";
import TeamHorizontalComparison from "./TeamHorizontalComparison";
import { TeamInjuryBreakdown, TeamInjuryKpis, TeamInjuryList } from "./TeamInjuries";
import TeamLeaderboard from "./TeamLeaderboard";
import TeamMatchSummary from "./TeamMatchSummary";
import TeamRosterMatrix from "./TeamRosterMatrix";
import TeamSeasonStats from "./TeamSeasonStats";
import TeamStackedBars from "./TeamStackedBars";
import TeamStatusCounts from "./TeamStatusCounts";
import TeamTrendLine from "./TeamTrendLine";
import Unsupported from "./Unsupported";

// GPS a lo largo del tiempo: el payload de equipo tiene la misma forma que el
// del perfil, así que el reporte dibuja con los mismos componentes.
const comoPerfil = (C: React.ComponentType<{ widget: DashboardWidget }>) =>
  function TeamGpsWidget({ widget }: { widget: TeamReportWidget }) {
    return <C widget={{ ...widget, display_config: {} } as unknown as DashboardWidget} />;
  };

const teamWidgetRegistry: Record<
  string,
  React.ComponentType<{ widget: TeamReportWidget }>
> = {
  team_horizontal_comparison: TeamHorizontalComparison,
  team_roster_matrix: TeamRosterMatrix,
  team_status_counts: TeamStatusCounts,
  team_trend_line: TeamTrendLine,
  team_distribution: TeamDistribution,
  team_boxplot: TeamBoxplot,
  team_active_records: TeamActiveRecords,
  team_activity_coverage: TeamActivityCoverage,
  team_leaderboard: TeamLeaderboard,
  team_goal_progress: TeamGoalProgress,
  team_alerts: TeamAlerts,
  team_stacked_bars: TeamStackedBars,
  team_match_summary: TeamMatchSummary,
  team_activity_log: TeamActivityLog,
  team_daily_grouped_bars: TeamDailyGroupedBars,
  team_season_stats: TeamSeasonStats,
  team_injury_kpis: TeamInjuryKpis,
  team_injury_list: TeamInjuryList,
  team_injury_breakdown: TeamInjuryBreakdown,
  team_gauge: TeamGauge,
  team_dual_axis_bar_line: comoPerfil(DualAxisBarLine),
  team_kpi_card: comoPerfil(KpiCard),
  team_session_log: comoPerfil(SessionLog),
};

export function renderTeamWidget(widget: TeamReportWidget): React.ReactNode {
  const Component = teamWidgetRegistry[widget.chart_type];
  if (!Component) {
    return <Unsupported widget={widget} />;
  }
  return <Component widget={widget} />;
}

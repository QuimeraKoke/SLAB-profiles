/** Planificación kinésica — cliente (backend kine_plan/api.py, /api/kine). */
import { api, getToken } from "@/lib/api";

export type ActivityKind = "series" | "tiempo" | "tarea";

export interface KineArea {
  id: string;
  name: string;
  color: string;
  department: string | null;
  responsables: { id: number; name: string }[];
  is_active: boolean;
}

export interface KineMeta {
  club_id: string;
  areas: KineArea[];
  kinds: { value: ActivityKind; label: string }[];
  load_units: string[];
  can_coordinate: boolean;
  editable_area_ids: string[];
}

export interface KineActivity {
  id: string;
  name: string;
  kind: ActivityKind;
  areas: { id: string; name: string; color: string }[];
  region: string;
  tags: string[];
  sets: number | null;
  reps: string;
  duration_min: number | null;
  load: number | null;
  load_unit: string;
  rest_sec: number | null;
  equipment: string;
  instructions: string;
  media_url: string;
  easier: string;
  harder: string;
  notes: string;
  is_active: boolean;
}

export type KineActivityIn = Omit<KineActivity, "id" | "areas"> & { area_ids: string[] };

export interface ImportPreview {
  rows: { line: number; name: string; action: "crear" | "actualizar"; errors: string[] }[];
  create: number;
  update: number;
  errors: number;
  committed: boolean;
}

export const fetchKineMeta = () => api<KineMeta>("/kine/meta");

export const fetchActivities = (params: { q?: string; area?: string; kind?: string; includeInactive?: boolean }) => {
  const sp = new URLSearchParams();
  if (params.q) sp.set("q", params.q);
  if (params.area) sp.set("area", params.area);
  if (params.kind) sp.set("kind", params.kind);
  if (params.includeInactive) sp.set("include_inactive", "true");
  return api<{ activities: KineActivity[] }>(`/kine/activities?${sp}`);
};

export const saveActivity = (body: KineActivityIn, id?: string) =>
  api<KineActivity>(id ? `/kine/activities/${id}` : "/kine/activities", {
    method: id ? "PATCH" : "POST",
    body: JSON.stringify(body),
  });

export function importActivities(file: File, commit: boolean): Promise<ImportPreview> {
  const fd = new FormData();
  fd.append("file", file);
  return api<ImportPreview>(`/kine/activities/import${commit ? "?commit=true" : ""}`, { method: "POST", body: fd });
}

export async function downloadActivitiesTemplate(): Promise<void> {
  const base = process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") ?? "http://localhost:8000/api";
  const token = getToken();
  const res = await fetch(`${base}/kine/activities/template.xlsx`, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = "maestro-ejercicios.xlsx";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/** "3 × 6 · 20 kg" / "20 min" / "Tarea". */
export function prescriptionLabel(p: {
  kind: ActivityKind; sets: number | null; reps: string; duration_min: number | null;
  load: number | null; load_unit: string;
}): string {
  if (p.kind === "tarea") return "Tarea";
  if (p.kind === "tiempo") return p.duration_min != null ? `${p.duration_min} min` : "Tiempo";
  const sr = p.sets && p.reps ? `${p.sets} × ${p.reps}` : p.sets ? `${p.sets} series` : p.reps || "";
  const load = p.load != null ? `${p.load} ${p.load_unit}`.trim() : p.load_unit;
  return [sr, load].filter(Boolean).join(" · ") || "Series";
}

// One host per club: talleres.s-lab.cl, uchile.s-lab.cl, … (backend:
// core.tenancy). DNS and Railway carry a wildcard, so a club only needs its
// `subdomain`, set in SLAB Admin.
//
// The base domain is SLAB Admin's host without its first label
// (admin.s-lab.cl → s-lab.cl), so there is no extra build variable. Without
// NEXT_PUBLIC_ADMIN_URL (local dev) there is no split and all of this is a
// no-op.
import { ADMIN_HOST } from "@/lib/adminSite";

export const TENANT_BASE: string | null = (() => {
  if (!ADMIN_HOST) return null;
  const dot = ADMIN_HOST.indexOf(".");
  return dot > 0 ? ADMIN_HOST.slice(dot + 1) : null;
})();

/** The club label of the current host ("talleres"), or null when the page
 *  is not on a club host (SLAB Admin, the Railway domain, local dev). */
export function currentClubSubdomain(): string | null {
  if (!TENANT_BASE || typeof window === "undefined") return null;
  const host = window.location.host.toLowerCase();
  const suffix = `.${TENANT_BASE}`;
  if (!host.endsWith(suffix)) return null;
  const label = host.slice(0, -suffix.length);
  if (!label || label.includes(".") || host === ADMIN_HOST) return null;
  return label;
}

/** Origin of a club's host, e.g. https://talleres.s-lab.cl. */
export function clubOrigin(subdomain: string): string | null {
  if (!TENANT_BASE || typeof window === "undefined") return null;
  return `${window.location.protocol}//${subdomain}.${TENANT_BASE}`;
}

/** True when a club account is on a host that isn't its club's. */
export function onWrongClubHost(clubSubdomain: string | null | undefined): boolean {
  if (!TENANT_BASE || !clubSubdomain) return false;
  return currentClubSubdomain() !== clubSubdomain;
}

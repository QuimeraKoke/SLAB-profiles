// SLAB Admin lives on its own host (e.g. https://admin.s-lab.cl) so the
// platform account never wanders into a club's screens.
//
// NEXT_PUBLIC_ADMIN_URL is inlined at build time (like NEXT_PUBLIC_API_URL)
// and read by both the browser and `src/proxy.ts`. When it's unset (local
// dev without the split) everything runs on one host and SLAB Admin is just
// the /plataforma section with its own layout.
import type { ApiUser, Membership } from "@/lib/types";

export const ADMIN_URL = process.env.NEXT_PUBLIC_ADMIN_URL?.replace(/\/$/, "") || null;
export const ADMIN_HOST = ADMIN_URL ? new URL(ADMIN_URL).host : null;
export const ADMIN_HOME = "/plataforma";

/** Absolute link to SLAB Admin (or the local section when not split). */
export const adminHref = (path: string = ADMIN_HOME) => (ADMIN_URL ? `${ADMIN_URL}${path}` : path);

/** True when the current page is served from the admin host. */
export function onAdminHost(): boolean {
  if (!ADMIN_HOST || typeof window === "undefined") return false;
  return window.location.host === ADMIN_HOST;
}

/** Every superuser is a platform account: SLAB Admin only, never club screens
 *  (a stray membership doesn't change that). Mirrors `api.auth.is_platform_admin`. */
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function isPlatformAdmin(user: ApiUser | null, _membership?: Membership | null): boolean {
  return !!user?.is_superuser;
}

export const isAdminPath = (pathname: string) =>
  pathname === ADMIN_HOME || pathname.startsWith(`${ADMIN_HOME}/`);

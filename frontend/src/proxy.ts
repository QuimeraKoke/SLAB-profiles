import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

// Host split between the club app and SLAB Admin (see lib/adminSite.ts).
//  - On the admin host only /plataforma/* and the auth pages exist; anything
//    else goes to /plataforma.
//  - On any other host /plataforma/* is sent to the admin host.
// Without NEXT_PUBLIC_ADMIN_URL (local dev) there is no split: pass through.
const ADMIN_URL = process.env.NEXT_PUBLIC_ADMIN_URL?.replace(/\/$/, "") || null;
const ADMIN_HOST = ADMIN_URL ? new URL(ADMIN_URL).host : null;

// Reachable on both hosts (login, password flows, privacy notice).
const SHARED = ["/login", "/recuperar", "/restablecer", "/cambiar-contrasena", "/privacidad"];

const isUnder = (path: string, base: string) => path === base || path.startsWith(`${base}/`);

export function proxy(request: NextRequest) {
  if (!ADMIN_URL || !ADMIN_HOST) return NextResponse.next();

  const host = request.headers.get("x-forwarded-host") ?? request.headers.get("host");
  const { pathname, search } = request.nextUrl;
  const isAdminArea = isUnder(pathname, "/plataforma");

  if (host === ADMIN_HOST) {
    if (isAdminArea || SHARED.some((p) => isUnder(pathname, p))) return NextResponse.next();
    return NextResponse.redirect(new URL("/plataforma", ADMIN_URL));
  }
  if (isAdminArea) {
    return NextResponse.redirect(new URL(`${pathname}${search}`, ADMIN_URL));
  }
  return NextResponse.next();
}

export const config = {
  // Pages only: skip Next internals and static files.
  matcher: ["/((?!_next/static|_next/image|favicon.ico|.*\\.(?:png|jpg|jpeg|svg|ico|webp|txt|xml)$).*)"],
};

"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useRouter, usePathname } from "next/navigation";

import { api, ApiError, getToken, setToken } from "@/lib/api";
import {
  ADMIN_HOME,
  ADMIN_HOST,
  ADMIN_URL,
  adminHref,
  isAdminPath,
  isPlatformAdmin,
  onAdminHost,
} from "@/lib/adminSite";
import { onWrongClubHost } from "@/lib/tenant";
import type { ApiUser, LoginResponse, MeResponse, Membership } from "@/lib/types";

interface AuthContextType {
  user: ApiUser | null;
  membership: Membership | null;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  /** Adopt a session the API just issued (e.g. after a reset link). */
  startSession: (res: LoginResponse) => void;
  /** Replace the current user after a change the API reported back. */
  setMe: (me: MeResponse) => void;
}

// Reachable without a session: the login screen and the "Olvidé mi
// contraseña" flow (request a link, then follow it).
const PUBLIC_PATHS = ["/login", "/recuperar", "/restablecer", "/privacidad"];
// Where a user with a temporary password is held until they replace it.
export const CHANGE_PASSWORD_PATH = "/cambiar-contrasena";

const CLUB_HOME = "/centro-de-mando";

/** Where an account lands after signing in. The platform account (superuser
 *  without a club) goes to SLAB Admin; everyone else to the Centro de mando. */
function landingPath(user: ApiUser, membership: Membership | null): string {
  if (user.must_change_password) return CHANGE_PASSWORD_PATH;
  return isPlatformAdmin(user, membership) ? ADMIN_HOME : CLUB_HOME;
}

/** Reject a sign-in on the wrong site before storing any session. */
function wrongSiteError(res: LoginResponse): ApiError | null {
  if (onAdminHost() && !res.user.is_superuser) {
    return new ApiError(403, "Esta cuenta no tiene acceso a SLAB Admin.");
  }
  if (ADMIN_URL && !onAdminHost() && isPlatformAdmin(res.user, res.membership)) {
    return new ApiError(
      403,
      `Esta es una cuenta de administración de la plataforma. Ingresa en ${ADMIN_HOST}.`,
    );
  }
  return null;
}

/** A club account on another club's host (or on a host with no club):
 *  the session continues on its own host. The token lives in this origin's
 *  localStorage, so the API mints a one-minute code the club host redeems
 *  (api.routers.auth_handoff). Resolves only if the redirect failed. */
async function continueOnClubHost(user: ApiUser, membership: Membership | null): Promise<boolean> {
  if (user.is_superuser || !onWrongClubHost(membership?.club.subdomain)) return false;
  try {
    const { url } = await api<{ url: string }>("/auth/handoff", { method: "POST" });
    setToken(null);
    window.location.replace(url);
    return true;
  } catch {
    return false;
  }
}

/** ?handoff=<code> from another club host → a session here. Memoised: the
 *  code works for a minute and the mount effect may run twice (dev). */
let handoffOnce: Promise<LoginResponse | null> | null = null;
function redeemHandoff(): Promise<LoginResponse | null> {
  handoffOnce ??= redeemHandoffNow();
  return handoffOnce;
}

async function redeemHandoffNow(): Promise<LoginResponse | null> {
  const params = new URLSearchParams(window.location.search);
  const code = params.get("handoff");
  if (!code) return null;
  params.delete("handoff");
  const rest = params.toString();
  window.history.replaceState(null, "", `${window.location.pathname}${rest ? `?${rest}` : ""}`);
  try {
    return await api<LoginResponse>("/auth/handoff/redeem", {
      method: "POST",
      body: JSON.stringify({ code }),
    });
  } catch {
    return null;
  }
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<ApiUser | null>(null);
  const [membership, setMembership] = useState<Membership | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();
  const pathname = usePathname();

  // Hydrate the current user from the token on mount.
  useEffect(() => {
    let cancelled = false;
    async function hydrate() {
      const handed = await redeemHandoff();
      if (handed) setToken(handed.access_token, handed.expires_at);
      const token = getToken();
      if (!token) {
        setLoading(false);
        return;
      }
      try {
        const me = await api<MeResponse>("/auth/me");
        // Leaves the page (keeps "Loading…") when this isn't the club's host.
        if (await continueOnClubHost(me.user, me.membership)) return;
        if (!cancelled) {
          setUser(me.user);
          setMembership(me.membership);
        }
      } catch {
        setToken(null);
      }
      if (!cancelled) setLoading(false);
    }
    hydrate();
    return () => {
      cancelled = true;
    };
  }, []);

  // Route guard.
  useEffect(() => {
    if (loading) return;
    if (!user && !PUBLIC_PATHS.includes(pathname)) {
      router.push("/login");
    } else if (user?.must_change_password && pathname !== CHANGE_PASSWORD_PATH) {
      router.push(CHANGE_PASSWORD_PATH);
    } else if (user && pathname === "/login") {
      // Club staff land on the Centro de mando (daily command-center view);
      // the platform account lands on SLAB Admin.
      router.push(landingPath(user, membership));
    } else if (user && !PUBLIC_PATHS.includes(pathname) && pathname !== CHANGE_PASSWORD_PATH) {
      const platformAdmin = isPlatformAdmin(user, membership);
      if (onAdminHost() && !user.is_superuser) {
        // A club account has no business on the admin host.
        setToken(null);
        void Promise.resolve().then(() => {
          setUser(null);
          setMembership(null);
          router.push("/login");
        });
      } else if (platformAdmin && !isAdminPath(pathname)) {
        // The platform account never opens club screens: without a club it
        // would see every team mixed together (the API refuses it anyway).
        if (ADMIN_URL && !onAdminHost()) {
          setToken(null);
          window.location.href = adminHref();
        } else {
          router.replace(ADMIN_HOME);
        }
      } else if (!user.is_superuser && isAdminPath(pathname)) {
        router.replace(CLUB_HOME);
      }
    }
  }, [user, membership, loading, pathname, router]);

  const startSession = useCallback(
    (res: LoginResponse) => {
      setToken(res.access_token, res.expires_at);
      setUser(res.user);
      setMembership(res.membership);
      router.push(landingPath(res.user, res.membership));
    },
    [router],
  );

  const setMe = useCallback((me: MeResponse) => {
    setUser(me.user);
    setMembership(me.membership);
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await api<LoginResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      const wrongSite = wrongSiteError(res);
      if (wrongSite) throw wrongSite;
      if (!res.user.is_superuser && onWrongClubHost(res.membership?.club.subdomain)) {
        setToken(res.access_token, res.expires_at);
        if (await continueOnClubHost(res.user, res.membership)) return;
      }
      startSession(res);
    },
    [startSession],
  );

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
    setMembership(null);
    router.push("/login");
  }, [router]);

  if (loading) {
    return (
      <div
        style={{
          display: "flex",
          width: "100%",
          height: "100vh",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        Loading...
      </div>
    );
  }

  return (
    <AuthContext.Provider value={{ user, membership, login, logout, startSession, setMe }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}

export { ApiError };

"use client";

import { useState, useEffect } from "react";
import Image from "next/image";
import Link from "next/link";
import { ApiError, useAuth } from "@/context/AuthContext";
import { api } from "@/lib/api";
import { currentClubSubdomain } from "@/lib/tenant";
import styles from "./page.module.css";

const VIDEO_PLAYLIST = [
  "/videos/soccer-cherring.mp4",
  "/videos/soccer-warm.mp4"
];

/** The club whose host this is (talleres.s-lab.cl), for the header.
 *  "missing" = a subdomain no club uses. */
type HostClub = { name: string; logo_url: string | null } | "missing" | null;

export default function LoginPage() {
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [bgVideo, setBgVideo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [hostClub, setHostClub] = useState<HostClub>(null);

  useEffect(() => {
    const sub = currentClubSubdomain();
    if (!sub) return;
    let cancelled = false;
    api<{ name: string; logo_url: string | null }>(
      `/public/club?subdomain=${encodeURIComponent(sub)}`,
    )
      .then((club) => !cancelled && setHostClub(club))
      .catch((err) => {
        if (!cancelled && err instanceof ApiError && err.status === 404) setHostClub("missing");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    // Pick a random video on the client to prevent hydration mismatch
    const randomIdx = Math.floor(Math.random() * VIDEO_PLAYLIST.length);
    setBgVideo(VIDEO_PLAYLIST[randomIdx]);
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email || !password) return;
    setError(null);
    setSubmitting(true);
    try {
      await login(email, password);
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.message
          : "Error de inicio de sesión. Inténtalo de nuevo.";
      setError(message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className={styles.container}>
      {/* Background Video */}
      {bgVideo && (
        <video
          key={bgVideo}
          src={bgVideo}
          autoPlay
          loop
          muted
          playsInline
          className={styles.videoBg}
        />
      )}
      <div className={styles.videoOverlay} />

      {/* Login Form */}
      <div className={styles.loginBox}>
        <div className={styles.logoContainer}>
          {/* 100×81 es la relación real del viewBox (537.46 : 437.38 = 1.229).
            * Antes decía 100×71, que era 1.408 — la relación del viewBox viejo,
            * el que recortaba 15 de los 147 puntos. Con la caja corregida esos
            * números dejaban el logo descentrado dentro de su hueco. */}
          <Image
            src="/slab-logo.svg"
            alt="SLAB Logo"
            width={100}
            height={81}
            className={styles.logoImage}
            priority
          />
          <h1 className={styles.logoText}>SLAB</h1>
          {hostClub && hostClub !== "missing" && (
            <div className={styles.hostClub}>
              {hostClub.logo_url && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={hostClub.logo_url} alt="" className={styles.hostClubLogo} />
              )}
              <span>{hostClub.name}</span>
            </div>
          )}
        </div>

        {hostClub === "missing" ? (
          <p role="alert" className={styles.hostMissing}>
            No hay ningún club en esta dirección. Revisa el enlace que te enviaron.
          </p>
        ) : (
        <form className={styles.form} onSubmit={handleSubmit}>
          <div className={styles.inputGroup}>
            <label htmlFor="email" className={styles.label}>Correo</label>
            <input
              id="email"
              type="email"
              className={styles.input}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="ronal@dinho.com"
              autoComplete="email"
              required
            />
          </div>

          <div className={styles.inputGroup}>
            <label htmlFor="password" className={styles.label}>Contraseña</label>
            <input
              id="password"
              type="password"
              className={styles.input}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={"•".repeat(15)}
              autoComplete="current-password"
              required
            />
          </div>

          {error && (
            <div role="alert" style={{ color: "#dc2626", fontSize: 14 }}>
              {error}
            </div>
          )}

          <Link href="/recuperar" className={styles.forgotLink}>
            ¿Olvidaste tu contraseña?
          </Link>

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <label className={styles.checkboxGroup}>
              <input type="checkbox" className={styles.checkbox} defaultChecked />
              Mantener sesión iniciada
            </label>

            <button type="submit" className={styles.submitButton} disabled={submitting}>
              {submitting ? "Ingresando…" : "Ingresar"}
            </button>
          </div>
        </form>
        )}

        <Link href="/privacidad" className={styles.privacyLink}>
          Privacidad y tus datos
        </Link>
      </div>
    </main>
  );
}

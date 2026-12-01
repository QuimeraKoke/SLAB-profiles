"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import Breadcrumbs, { BreadcrumbProvider } from "@/components/layout/Breadcrumbs";
import { ConfirmProvider } from "@/components/ui/ConfirmDialog/ConfirmDialog";
import { ToastProvider } from "@/components/ui/Toast/Toast";
import { useAuth } from "@/context/AuthContext";
import styles from "./layout.module.css";

// SLAB Admin shell: deliberately NOT the club dashboard — no category picker,
// no club sidebar, no team assistant. Only platform screens live here.
const NAV = [
  { label: "Clubes", href: "/plataforma" },
  { label: "Usuarios", href: "/plataforma/usuarios" },
  { label: "Uso", href: "/plataforma/uso" },
];

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const pathname = usePathname();

  if (!user?.is_superuser) {
    // The route guard in AuthContext redirects; render nothing meanwhile.
    return null;
  }

  // /plataforma/<clubId> belongs to "Clubes"; /plataforma/usuarios|uso to theirs.
  const section = pathname.split("/")[2] ?? "";
  const isActive = (href: string) =>
    href === "/plataforma"
      ? !["usuarios", "uso"].includes(section)
      : pathname === href || pathname.startsWith(`${href}/`);

  return (
    <ToastProvider>
      <ConfirmProvider>
        <BreadcrumbProvider>
          <div className={styles.wrapper}>
            <a href="#main-content" className={styles.skipLink}>Saltar al contenido</a>
            <header className={styles.header}>
              <span className={styles.brand}>SLAB <strong>Admin</strong></span>
              <nav aria-label="SLAB Admin" className={styles.nav}>
                {NAV.map((item) => (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={styles.navLink}
                    aria-current={isActive(item.href) ? "page" : undefined}
                  >
                    {item.label}
                  </Link>
                ))}
              </nav>
              <div className={styles.account}>
                <span className={styles.email}>{user.email}</span>
                <button type="button" className={styles.logout} onClick={logout}>
                  Cerrar sesión
                </button>
              </div>
            </header>
            <main id="main-content" className={styles.content} tabIndex={-1}>
              <Breadcrumbs />
              {children}
            </main>
          </div>
        </BreadcrumbProvider>
      </ConfirmProvider>
    </ToastProvider>
  );
}

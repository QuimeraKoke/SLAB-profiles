"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import styles from "./KineConfigTabs.module.css";

/** Pestañas de Administración › Configuración kinésica: cada una es su propia
 *  página (la URL es la pestaña, como pide la convención del proyecto). */
const TABS = [
  { href: "/configuraciones/ejercicios", label: "Ejercicios" },
  { href: "/configuraciones/protocolos", label: "Protocolos" },
  { href: "/configuraciones/areas-kine", label: "Áreas y responsables" },
];

export default function KineConfigTabs() {
  const path = usePathname();
  return (
    <nav className={styles.tabs} aria-label="Configuración kinésica">
      {TABS.map((t) => (
        <Link key={t.href} href={t.href} className={path === t.href ? styles.on : styles.tab}
          aria-current={path === t.href ? "page" : undefined}>
          {t.label}
        </Link>
      ))}
    </nav>
  );
}

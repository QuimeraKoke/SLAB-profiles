"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";

import SessionSheet from "@/components/kine/SessionSheet";

function Inner() {
  const sp = useSearchParams();
  const jugador = sp.get("jugador") ?? "";
  if (!jugador) return <p style={{ padding: 16 }}>Abre una sesión nueva desde el perfil del jugador o su microciclo.</p>;
  return <SessionSheet playerId={jugador} date={sp.get("fecha") ?? undefined} />;
}

export default function NuevaSesionPage() {
  return <Suspense fallback={null}><Inner /></Suspense>;
}

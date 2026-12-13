"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";

import CycleSheet from "@/components/kine/CycleSheet";

function Inner() {
  const sp = useSearchParams();
  const jugador = sp.get("jugador") ?? "";
  if (!jugador) return <p style={{ padding: 16 }}>Crea el plan de la semana desde Planificación kinésica, en la columna «Plan semana» del jugador.</p>;
  return <CycleSheet playerId={jugador} start={sp.get("inicio") ?? undefined} />;
}

export default function NuevoMicrocicloPage() {
  return <Suspense fallback={null}><Inner /></Suspense>;
}

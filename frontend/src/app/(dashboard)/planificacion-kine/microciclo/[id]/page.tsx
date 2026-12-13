"use client";

import { use } from "react";

import CycleSheet from "@/components/kine/CycleSheet";

export default function MicrocicloPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <CycleSheet key={id} id={id} />;
}

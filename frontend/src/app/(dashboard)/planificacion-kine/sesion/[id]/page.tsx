"use client";

import { use } from "react";

import SessionSheet from "@/components/kine/SessionSheet";

export default function SesionPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <SessionSheet key={id} id={id} />;
}

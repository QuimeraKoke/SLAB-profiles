import { redirect } from "next/navigation";

// Sin listado propio: las sesiones y los microciclos se abren desde el perfil
// del jugador o desde la semana. La miga de pan apunta aquí.
export default function Page() {
  redirect("/planificacion-kine");
}

# Plan — Planificación kinésica

> Etapa: **diseño** (2026-11-26). Nada implementado todavía.
> Origen: visita a U. de Chile, primer equipo (notas manuscritas → PRD, punto
> "Kinesiología: proceso de planificación → bitácora → planificación diaria").
> Hermano de `PLAN_CONTROL_CARGA.md`: lo que Control de carga es para la carga
> física, esto es para el trabajo del staff kinésico.

---

## 1. Qué se busca, en una línea

**Estandarizar cómo planifica y registra su trabajo cada área kinésica.** Hoy
se planifica en papel y cada profesional lo hace a su manera. El módulo da un
lugar único donde cada uno planifica **lo suyo** para la semana, lo ejecuta
marcando **qué se hizo y cuánto**, y la coordinación ve **todo**.

## 2. Decisiones tomadas (2026-11-26)

| # | Decisión | Consecuencia |
|---|---|---|
| 1 | La unidad es **la semana**, como en Control de carga | El plan se arma por semana; cada día muestra su etiqueta MD y el partido |
| 2 | **Por día, sin horario** | No hay agenda por hora ni capacidad de salas (queda para una etapa futura) |
| 3 | **Prescripción detallada**: ejercicios con series, repeticiones y carga, y registro de **cuánto hizo** | El ítem de un plan tiene "prescrito" y "realizado" por separado; el cumplimiento se mide en series/reps, no sólo en sí/no |
| 4 | **Cada área planifica y marca lo suyo**; la coordinación (Diego y Hugo) ve todo | Permiso por área + un permiso nuevo "ver toda la planificación kinésica" |
| 5 | **Reemplaza el Plan kinésico del Daily** | Ver §8. Uso real verificado en prod: 94 filas, 86 de ellas en jul–ago, 8 desde septiembre (3 en los últimos 30 días). Se dejó de usar |
| 6 | Hoy **no hay planilla**: papel y cada uno a su modo | No hay formato que respetar: el catálogo y las plantillas los define el club con nosotros. Es la oportunidad de estandarizar |

## 3. Lo que ya existe y se reutiliza

| Pieza | Estado | Uso en este módulo |
|---|---|---|
| Calendario de partidos (`events.Event`, API-Football / COMET) | Vivo | Etiqueta MD de cada día de la semana |
| `load_control` (microciclos, `labels.py`) | Vivo, **sólo Sub 20 tiene semanas** (1 microciclo) | Se reutiliza la lógica de etiquetas MD. Si existe un microciclo de carga para ese equipo y semana, la semana kinésica lo enlaza (muestra el % de carga del día); si no, funciona sola |
| Departamentos Kinesiológico, Masoterapia, Podología | Existen en U. de Chile | Cada **área** pertenece a un departamento → define quién la planifica (membresía del staff) |
| Lesiones (`Episode`, etapas RTT/RTP, `injury_metrics`) | Vivo | Sugerencias de readaptación según etapa (Etapa 2) |
| Molestias del check-in (`pain_zones`) | Vivo | Sugerencia de masoterapia en la zona (Etapa 2) |
| Masoterapia / Podología (formularios con mapa corporal; 461 / 72 registros) | Vivo | Marcar realizado puede crear ese registro (Etapa 3) |
| Notas de kine (2.780, sync desde su planilla) | Vivo | Siguen como bitácora; el plan no las reemplaza |
| Tablero por jugador de Medicación (`BoardForm`) | Vivo | Mismo patrón de UI: jugadores × fichas + modal, celular y PC |
| `KineDailyEntry` (Plan kinésico del Daily) | Casi en desuso | Se reemplaza (§8); las 94 filas quedan como historia |

## 4. Conceptos

```
Área            Gimnasio · Clínica · Cancha · Recuperación (dpto. Kinesiológico)
                Masoterapia (dpto. Masoterapia) · Podología (dpto. Podología)
                → configurable por club; cada una con color y departamento

Actividad       el catálogo del club, por área. Tres formas de prescribir:
(catálogo)        series   → series × repeticiones × carga   (Nórdico 3×6 · peso corporal)
                  tiempo   → duración (+ zona opcional)        (Descarga isquios · 20 min)
                  tarea    → hecho / no hecho                  (Control podológico)

Protocolo       lista ordenada de actividades con su prescripción por defecto
(plantilla)       "Prevención isquios"   = Nórdico 3×6 · Puente unipodal 3×12 · Copenhague 3×8
                  "Recuperación MD+1"    = Crioterapia 10 min · Descarga 20 min
                  "Readaptación tobillo F1" = …

Semana          una por equipo (categoría) y semana calendario (lunes–domingo),
                con sus 7 días etiquetados MD desde el calendario de partidos

Tarea           jugador × día × área: el trabajo planificado.
                Responsable, objetivo, y sus ítems (actividades con prescripción)
                Estado: planificada → realizada / parcial / no realizada (motivo)

Ítem            una actividad dentro de la tarea:
                  prescrito: series, reps, carga, duración
                  realizado: series hechas, reps por serie, carga usada, comentario
```

**Cumplimiento de un ítem** (series): `Σ reps realizadas ÷ Σ reps prescritas`.
Tiempo: `minutos realizados ÷ prescritos`. Tarea: 0 o 100 %. El de la tarea es
el promedio de sus ítems; el del jugador o el área en la semana, el promedio
ponderado de sus tareas. Una tarea sin registrar **no es 0 %**: es "sin
registro" (misma regla que Control de carga: *sin dato ≠ cero*).

## 5. Modelo de datos (app nueva `kine_plan`)

| Modelo | Campos principales |
|---|---|
| `KineArea` | club, nombre, color, departamento (FK), orden, activa |
| `KineActivity` | club, área, nombre, descripción, `kind` (series/tiempo/tarea), series/reps/carga/duración por defecto, unidad de carga (kg, banda, % PC…), video/enlace opcional, zona corporal opcional, activa |
| `KineProtocol` | club, área, nombre, descripción, ítems (FK `KineProtocolItem`: actividad, orden, prescripción) |
| `KineWeek` | categoría, `start_date` (lunes), estado borrador/publicada, notas, microciclo de carga enlazado (opcional), creado por |
| `KineTask` | semana, fecha, jugador, área, responsable (usuario), objetivo, protocolo de origen (opcional), estado, motivo si no se hizo, registrado por / cuándo |
| `KineTaskItem` | tarea, actividad, orden, **prescrito** (series, reps, carga, duración), **realizado** (series hechas, reps por serie `[6,6,4]`, carga, duración, comentario) |

Todo auditado en el Registro (modelos agregados a `audit.tracking`).

### 5.1 Maestro de ejercicios (Administración › Maestro de ejercicios)

Pantalla propia para cargar y mantener el catálogo (`KineActivity`), no el
admin de Django. Lista con buscador y filtros (área, región, tipo, etiqueta),
alta/edición en modal, activar/desactivar (nunca borrar algo ya usado en un
plan) e **importar desde Excel** con una planilla descargable (como el
"Subir archivo" de los exámenes).

| Campo | Ejemplo | Obligatorio |
|---|---|---|
| Nombre | Nórdico excéntrico | Sí |
| Área(s) | Gimnasio | Sí |
| Tipo de prescripción | series / tiempo / tarea | Sí |
| Región / grupo muscular | Isquiotibiales | No |
| Objetivo / etiquetas | prevención · fuerza excéntrica · readaptación | No |
| Prescripción por defecto | 3 × 6 · peso corporal · descanso 90″ | No |
| Unidad de carga | kg · banda · % peso corporal · sin carga | No |
| Material | banco nórdico, partner | No |
| Indicaciones | "Bajar en 4″, controlar la caída" | No |
| Video / imagen | enlace | No |
| Progresiones | más fácil: Nórdico asistido con banda · más difícil: Nórdico con chaleco | No |

## 6. Permisos y responsables

**Configuración por área** (Administración › Áreas kinésicas): cada área
tiene su color, su departamento y sus **responsables** (usuarios). Un
responsable planifica y marca su área. La lista de responsables se edita ahí
mismo; no hace falta tocar roles.

| Rol / permiso | Quién | Puede |
|---|---|---|
| Responsable de área | los usuarios asignados al área (o, si el área no tiene responsables, quien tenga acceso a su departamento) | Planificar y marcar SU área |
| **Coordinación kinésica** (rol nuevo: `kine_plan.view_all` + editar todas las áreas + maestro de ejercicios + protocolos + configurar áreas) | Diego, Hugo y Jorge desde el día 1 | Ver y editar todo, y configurar a los responsables después |

Así se arranca con tres personas que cargan todo, y cuando el club defina
quién lleva cada área, la coordinación lo asigna sin pasar por nosotros.
Cada usuario ve por defecto su área; la coordinación, todas con filtro.

## 7. Pantallas

### 7.1 Semana (principal) — `/planificacion-kine`
- Selector de semana (‹ semana ›) y de área (por defecto la del usuario).
- Grilla **jugadores × 7 días**, cada día con su etiqueta MD y el rival.
- Cada celda: fichas por tarea (color del área, nombre del protocolo o de la
  primera actividad, "+2"), y el estado (● realizada, ◐ parcial, ○ pendiente,
  ✕ no realizada).
- Celular: un día a la vez (pestañas L M X J V S D), jugadores en tarjetas.
- Acciones: agregar tarea (modal), **aplicar protocolo a varios jugadores**,
  copiar a otros días, **copiar la semana anterior**, publicar.

### 7.2 Modal de tarea (planificar)
- Área, responsable, objetivo.
- "Desde protocolo" (carga sus ítems) o actividades sueltas del catálogo.
- Por ítem: series × reps × carga (o duración), editable; agregar / quitar /
  reordenar ítems.
- "Copiar a otros jugadores / días".

### 7.3 Ejecución (marcar lo realizado) — celular primero
- Lista "Hoy · mi área": jugador → sus tareas.
- Por ítem de series: "Prescrito 3×6" y botones por serie con las reps hechas
  (precargadas con lo prescrito; se toca para bajar). Un botón **"Todo
  completo"** por tarea para el caso normal (un toque).
- Tarea no realizada → motivo (lesión, no se presentó, falta de tiempo,
  decisión médica, otro).

### 7.4 Jugador
- En su perfil (pestaña Kinesiológico): su semana, cumplimiento por área y la
  historia de semanas anteriores.

### 7.5 Cumplimiento (dashboard de Kinesiología, absorbe el Lote D)
- Por área y profesional: tareas planificadas / realizadas / parciales / no
  realizadas; % de cumplimiento; motivos.
- Por jugador: adherencia; quién no está completando su prevención.
- Actividades más usadas.

## 8. Reemplazo del Plan kinésico en el Daily

Hoy (`core.KineDailyEntry`): una tabla con texto libre por jugador y día.
Se cambia por una sección **"Plan kinésico"** que lee de este módulo:

- **Ayer:** lo planificado y lo hecho (estado + cumplimiento) — "¿se hizo?".
- **Hoy:** lo planificado, **editable** (agregar, editar y quitar tareas) —
  el CRUD que hoy permite la tabla, pero ya estructurado.
- Las 94 filas antiguas quedan visibles en un enlace "Historial (formato
  anterior)" y no se migran: son texto libre, no se pueden convertir a
  actividades del catálogo sin inventar.

## 9. Sugerencias automáticas (Etapa 2)

El sistema propone, el profesional acepta o descarta:

| Señal | Sugerencia |
|---|---|
| Lesión en readaptación (etapa intermedia/reintegro/RTT) | Protocolo de readaptación de la región, según etapa |
| Molestia en el check-in (zona) | Masoterapia en esa zona |
| Jugó ≥ 60′ en el partido | Protocolo "Recuperación MD+1" |
| Última CK sobre su caja habitual (boxplot) | Descarga / recuperación |
| Día MD-4 / MD-3 sin prevención asignada | Protocolo de prevención de la semana |

## 10. Etapas

| Etapa | Contenido | Esfuerzo |
|---|---|---|
| **1. Base** | Maestro de ejercicios (con importación Excel); áreas con responsables; protocolos; rol Coordinación kinésica (Diego, Hugo, Jorge); semana con grilla; modal de tarea con prescripción; aplicar protocolo a varios; copiar semana; ejecución con series/reps hechas | ~9–11 días |
| **2. Daily + jugador** | Reemplazo del Plan kinésico en el Daily (ayer/hoy, CRUD); pestaña del jugador | ~3 días |
| **3. Cumplimiento** | Dashboard de cumplimiento por área / profesional / jugador | ~3 días |
| **4. Sugerencias e integración** | Sugerencias automáticas (§9); realizado → registro de masoterapia / podología / bitácora de lesión | ~4–5 días |

## 11. Criterios de aceptación — Etapa 1

1. Un kinesiólogo abre la semana actual del Primer Equipo y ve los 7 días con
   su etiqueta MD (calculada desde los partidos aunque no haya microciclo de carga).
2. Aplica el protocolo "Prevención isquios" a 12 jugadores para el MD-3 en una
   sola acción; cada uno queda con sus 3 ejercicios y su prescripción.
3. Ajusta a un jugador la prescripción (3×6 → 2×6) sin afectar a los demás.
4. En el celular, marca "Todo completo" a 10 jugadores y a uno le registra
   `6, 6, 4` en la tercera serie; el cumplimiento de ese ítem queda en 89 %.
5. Marca otra tarea como no realizada con motivo "No se presentó".
6. El masoterapeuta sólo ve y edita el área Masoterapia; Diego/Hugo ven todas.
7. "Copiar semana anterior" duplica las tareas (sin lo realizado) a la semana nueva.
8. Todo cambio queda en el Registro (quién, cuándo, qué).

## 12. Para arrancar, necesitamos del club

1. **Lista de áreas** confirmada (propuesta: Gimnasio, Clínica, Cancha,
   Recuperación, Masoterapia, Podología) y quién es responsable de cada una.
2. **Catálogo inicial**: los ejercicios y tratamientos que más usan (aunque
   sea una lista en papel o WhatsApp) — lo cargamos nosotros como punto de
   partida.
3. **3–5 protocolos** que ya repiten (prevención semanal, recuperación MD+1,
   readaptación por región) para dejarlos como plantillas. Qué información
   pedir: §13.
4. Coordinación confirmada: **Diego, Hugo y Jorge** (rol "Coordinación kinésica").

## 13. Qué información pedir de protocolos y readaptación

### 13.1 Protocolo (prevención, recuperación, activación…)

| Dato | Ejemplo |
|---|---|
| Nombre y objetivo | Prevención isquios — reducir lesión de isquiotibiales |
| Área y responsable | Gimnasio · kinesiólogo de prevención |
| Cuándo se aplica | MD-4 y MD-3 · o "post-partido MD+1" · o "todo el plantel 2× semana" |
| A quién | Todo el plantel · por posición · jugadores con antecedente de lesión |
| Ejercicios en orden | Nórdico 3×6 · Puente unipodal 3×12 · Copenhague 3×8 |
| Por ejercicio | series, reps (o tiempo), carga, descanso, tempo/indicación |
| Progresión | semana 1–2: 3×5 · semana 3–4: 3×6 · después: con chaleco |
| Duración total aproximada | 20 min |

### 13.2 Readaptación (por lesión / región)

Es un protocolo **por fases**, y las fases calzan con las etapas de la lesión
que ya usa SLAB (aguda → intermedia → reintegro → reintegro parcial → RTT → RTP).

| Dato | Ejemplo (isquiotibial, lesión muscular) |
|---|---|
| Lesión / región a la que aplica | Isquiotibiales · lesión muscular (BAMIC 1–3) |
| Fases | F1 Protección · F2 Fuerza · F3 Carrera · F4 Retorno a entrenamiento |
| Por fase: objetivo | F2: recuperar fuerza excéntrica |
| Por fase: **criterio de entrada y de salida** | Salida F2: sin dolor (EVA 0) al nórdico, fuerza ≥ 90 % del lado sano |
| Por fase: ejercicios y prescripción | Puente isométrico 4×30″ · Nórdico asistido 3×5 · Peso muerto rumano 3×8 |
| Por fase: frecuencia | 5 días/semana |
| Por fase: duración típica | 5–10 días |
| Tests de control | Fuerza isométrica, Nordbord (VALD), CMJ, EVA |
| Contraindicaciones / señales de alarma | Dolor > 3 durante el ejercicio → volver a la fase anterior |

Con esto, una lesión en etapa "intermedia" puede sugerir sola su fase de
readaptación (Etapa 4, §9), y los criterios de salida se pueden mostrar como
checklist al cambiar de fase.

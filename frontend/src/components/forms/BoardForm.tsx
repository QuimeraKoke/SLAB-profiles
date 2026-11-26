"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";

import { api, ApiError } from "@/lib/api";
import Modal from "@/components/ui/Modal/Modal";
import { useConfirm } from "@/components/ui/ConfirmDialog/ConfirmDialog";
import { useToast } from "@/components/ui/Toast/Toast";
import type { ExamField, ExamTemplate } from "@/lib/types";
import { FieldInput, defaultValue, type FormValue } from "./DynamicUploader";
import styles from "./BoardForm.module.css";

/** Tablero por jugador (modo `board`, hoy Medicación).
 *
 *  Jugadores en filas y, en cada una, sus registros VIGENTES como fichas. Se
 *  toca un jugador, se abre un modal con sus registros —agregar, corregir,
 *  quitar— y al final se guarda TODO junto: el servidor aplica el diff en una
 *  transacción (`/board`, backend `api/board.py`). Se receta sobre lo que el
 *  jugador ya toma, no desde cero.
 */

interface Props {
  template: ExamTemplate;
  categoryId: string;
  /** Si se entró desde un perfil, ese jugador va primero. */
  initialPlayerId?: string;
  onCancel?: () => void;
}

interface BoardPlayer { id: string; first_name: string; last_name: string }
interface BoardRecord { id: string; player_id: string; result_data: Record<string, FormValue> }

type Values = Record<string, FormValue>;
interface Entry {
  uid: string;
  playerId: string;
  /** Id del registro guardado; vacío = nuevo. */
  id?: string;
  values: Values;
  /** Firma de lo guardado, para saber si se editó. */
  original?: string;
  deleted?: boolean;
}

let seq = 0;
const nextUid = () => `e${++seq}`;

function todayISO(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

const isBlank = (v: FormValue | undefined) =>
  v === null || v === undefined || v === "" || (Array.isArray(v) && v.length === 0);

/** Lo que viaja al servidor: números como número, vacíos como null. */
function toPayload(fields: ExamField[], values: Values): Values {
  const out: Values = {};
  for (const f of fields) {
    const v = values[f.key];
    if (f.type === "number") {
      out[f.key] = isBlank(v) ? null : typeof v === "number" ? v : Number(v);
    } else {
      out[f.key] = isBlank(v) ? null : v;
    }
  }
  return out;
}

const signature = (fields: ExamField[], values: Values) => JSON.stringify(toPayload(fields, values));

const RISK: Record<string, { tone: string; label: string }> = {
  PROHIBIDO: { tone: "danger", label: "Prohibido" },
  CONDICIONAL: { tone: "warn", label: "Condicional" },
  PERMITIDO: { tone: "ok", label: "Permitido" },
};

export default function BoardForm({ template, categoryId, initialPlayerId, onCancel }: Props) {
  const { toast } = useToast();
  const { confirm } = useConfirm();
  const cfg = template.input_config?.board ?? {};
  const titleKey = cfg.title_field ?? "medicamento";
  const detailKeys = cfg.detail_fields ?? [];
  const startKey = cfg.start_field ?? "fecha_inicio";
  const endKey = cfg.end_field ?? "fecha_fin";

  const fields = useMemo<ExamField[]>(
    () => (template.config_schema.fields ?? []).filter((f) => f.type !== "calculated" && f.type !== "file" && !f.form_hidden),
    [template],
  );
  const byKey = useMemo(() => Object.fromEntries(fields.map((f) => [f.key, f])), [fields]);
  const riskField = byKey[cfg.risk_field ?? ""];

  const [players, setPlayers] = useState<BoardPlayer[] | null>(null);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [openDays, setOpenDays] = useState(14);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await api<{ players: BoardPlayer[]; records: BoardRecord[]; open_ended_days: number }>(
        `/board?template_id=${template.id}&category_id=${categoryId}`,
      );
      setPlayers(res.players);
      setOpenDays(res.open_ended_days);
      setEntries(res.records.map((r) => {
        const values: Values = Object.fromEntries(fields.map((f) => [f.key, r.result_data[f.key] ?? ""]));
        return { uid: nextUid(), playerId: r.player_id, id: r.id, values, original: signature(fields, values) };
      }));
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof ApiError ? err.message : "No se pudo cargar el plantel.");
    }
  }, [template.id, categoryId, fields]);

  useEffect(() => {
    // Microtask: React 19 no quiere setState sincrónico dentro del efecto.
    Promise.resolve().then(load);
  }, [load]);

  const blank = (playerId: string): Entry => {
    const values: Values = Object.fromEntries(fields.map((f) => [f.key, defaultValue(f)]));
    // La fecha de fin es opcional: el default "hoy" de las fechas la dejaba
    // terminando el mismo día en que se receta.
    if (endKey in values) values[endKey] = "";
    if (startKey in values) values[startKey] = todayISO();
    return { uid: nextUid(), playerId, values };
  };

  const isNew = (e: Entry) => !e.id;
  const isEdited = (e: Entry) => !!e.id && !e.deleted && signature(fields, e.values) !== e.original;

  const changes = useMemo(() => {
    const create = entries.filter((e) => isNew(e) && !e.deleted);
    const update = entries.filter(isEdited);
    const remove = entries.filter((e) => e.id && e.deleted);
    return { create, update, remove, total: create.length + update.length + remove.length };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entries, fields]);

  const sortedPlayers = useMemo(() => {
    if (!players) return [];
    const q = query.trim().toLowerCase();
    const list = q
      ? players.filter((p) => `${p.first_name} ${p.last_name}`.toLowerCase().includes(q))
      : players;
    if (!initialPlayerId) return list;
    return [...list].sort((a, b) => Number(b.id === initialPlayerId) - Number(a.id === initialPlayerId));
  }, [players, query, initialPlayerId]);

  const nameOf = (id: string) => {
    const p = players?.find((x) => x.id === id);
    return p ? `${p.first_name} ${p.last_name}` : "";
  };

  const save = async () => {
    if (changes.total === 0) return;
    if (changes.remove.length > 0) {
      const ok = await confirm({
        title: `Quitar ${changes.remove.length} ${changes.remove.length === 1 ? "registro" : "registros"}`,
        message: "Los registros quitados se borran del historial del jugador. Esta acción no se puede deshacer.",
        confirmLabel: "Guardar y quitar",
        variant: "danger",
      });
      if (!ok) return;
    }
    setSaving(true);
    try {
      const res = await api<{ created: number; updated: number; deleted: number; wada_alerts: number }>("/board", {
        method: "POST",
        body: JSON.stringify({
          template_id: template.id,
          category_id: categoryId,
          create: changes.create.map((e) => ({ player_id: e.playerId, result_data: toPayload(fields, e.values) })),
          update: changes.update.map((e) => ({ id: e.id, result_data: toPayload(fields, e.values) })),
          delete: changes.remove.map((e) => e.id),
        }),
      });
      const parts = [
        res.created && `${res.created} ${res.created === 1 ? "nueva" : "nuevas"}`,
        res.updated && `${res.updated} ${res.updated === 1 ? "editada" : "editadas"}`,
        res.deleted && `${res.deleted} ${res.deleted === 1 ? "quitada" : "quitadas"}`,
      ].filter(Boolean);
      toast.success(`Guardado: ${parts.join(", ")}.`);
      if (res.wada_alerts > 0) {
        toast.info(`${res.wada_alerts} ${res.wada_alerts === 1 ? "registro quedó" : "registros quedaron"} con alerta WADA.`);
      }
      await load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "No se pudo guardar.");
    } finally {
      setSaving(false);
    }
  };

  const discard = async () => {
    if (changes.total > 0) {
      const ok = await confirm({
        title: "Descartar cambios",
        message: `Hay ${changes.total} ${changes.total === 1 ? "cambio" : "cambios"} sin guardar.`,
        confirmLabel: "Descartar",
        variant: "danger",
      });
      if (!ok) return;
    }
    if (onCancel) onCancel();
    else await load();
  };

  const chip = (e: Entry) => {
    const title = String(e.values[titleKey] ?? "") || "Sin nombre";
    const titleLabel = byKey[titleKey]?.option_labels?.[title] ?? title;
    const detail = detailKeys
      .map((k) => e.values[k])
      .filter((v) => !isBlank(v))
      .map((v) => String(v).toLowerCase())
      .join(" ");
    const risk = riskField ? RISK[(riskField.option_risk?.[String(e.values[riskField.key] ?? "")] ?? "").toUpperCase()] : undefined;
    const state = e.deleted ? "Se quita al guardar" : isNew(e) ? "Nuevo, sin guardar" : isEdited(e) ? "Editado, sin guardar" : "";
    return (
      <span
        key={e.uid}
        className={[
          styles.chip,
          e.deleted ? styles.chipDeleted : "",
          isNew(e) ? styles.chipNew : "",
          isEdited(e) ? styles.chipEdited : "",
        ].join(" ")}
        title={[titleLabel, detail, risk ? `WADA: ${risk.label}` : "", state].filter(Boolean).join(" · ")}
      >
        {risk && <span className={`${styles.dot} ${styles[risk.tone]}`} aria-hidden="true" />}
        <span className={styles.chipTitle}>{titleLabel}</span>
        {detail && <span className={styles.chipDetail}>· {detail}</span>}
        {risk && risk.tone !== "ok" && <span className={`${styles.riskTag} ${styles[risk.tone]}`}>{risk.label}</span>}
        {state && <span className={styles.srOnly}>({state})</span>}
      </span>
    );
  };

  if (loadError) return <div className={styles.error} role="alert">{loadError}</div>;
  if (!players) return <div className={styles.loading}>Cargando plantel…</div>;

  return (
    <div className={styles.wrapper}>
      <div className={styles.toolbar}>
        <input
          type="search"
          className={styles.search}
          placeholder="Buscar jugador…"
          aria-label="Buscar jugador"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <span className={styles.hint}>
          Se muestran las indicaciones vigentes: con fecha de fin desde hoy, o sin fecha de fin y de los
          últimos {openDays} días.
        </span>
      </div>

      <ul className={styles.list}>
        {sortedPlayers.map((p) => {
          const mine = entries.filter((e) => e.playerId === p.id);
          return (
            <li key={p.id} className={styles.row}>
              <button type="button" className={styles.rowBtn} onClick={() => setEditing(p.id)}>
                <span className={styles.name}>{p.first_name} {p.last_name}</span>
                <span className={styles.chips}>
                  {mine.length ? mine.map(chip) : <span className={styles.empty}>Sin indicaciones vigentes</span>}
                </span>
                <span className={styles.action}>{mine.length ? "Editar" : "+ Agregar"}</span>
              </button>
            </li>
          );
        })}
        {sortedPlayers.length === 0 && <li className={styles.emptyList}>Ningún jugador coincide.</li>}
      </ul>

      <div className={styles.saveBar}>
        <span className={styles.summary} aria-live="polite">
          {changes.total === 0
            ? "Sin cambios"
            : [
                changes.create.length && `${changes.create.length} nuevas`,
                changes.update.length && `${changes.update.length} editadas`,
                changes.remove.length && `${changes.remove.length} por quitar`,
              ].filter(Boolean).join(" · ")}
        </span>
        <button type="button" className={styles.cancel} onClick={discard} disabled={saving}>
          {onCancel ? "Cancelar" : "Descartar"}
        </button>
        <button type="button" className={styles.save} onClick={save} disabled={saving || changes.total === 0}>
          {saving ? "Guardando…" : `Guardar${changes.total ? ` (${changes.total})` : ""}`}
        </button>
      </div>

      {editing && (
        <PlayerModal
          key={editing}
          playerName={nameOf(editing)}
          playerId={editing}
          players={players}
          fields={fields}
          titleKey={titleKey}
          riskField={riskField}
          entries={entries.filter((e) => e.playerId === editing)}
          blank={blank}
          onClose={() => setEditing(null)}
          onDone={(next) => {
            setEntries((all) => [...all.filter((e) => e.playerId !== editing), ...next]);
            setEditing(null);
          }}
          onCopy={(values, targets) => {
            setEntries((all) => [
              ...all,
              ...targets.map((pid) => ({ ...blank(pid), values: { ...values } })),
            ]);
            toast.success(`Copiado a ${targets.length} ${targets.length === 1 ? "jugador" : "jugadores"}. Falta guardar.`);
          }}
        />
      )}
    </div>
  );
}

interface ModalProps {
  playerName: string;
  playerId: string;
  players: BoardPlayer[];
  fields: ExamField[];
  titleKey: string;
  riskField?: ExamField;
  entries: Entry[];
  blank: (playerId: string) => Entry;
  onClose: () => void;
  onDone: (entries: Entry[]) => void;
  onCopy: (values: Values, playerIds: string[]) => void;
}

/** Las indicaciones de UN jugador, editadas sobre un borrador: "Listo" las
 *  pasa al tablero (todavía sin guardar); cerrar las descarta. */
function PlayerModal({
  playerName, playerId, players, fields, titleKey, riskField, entries, blank, onClose, onDone, onCopy,
}: ModalProps) {
  const [draft, setDraft] = useState<Entry[]>(() =>
    entries.length ? entries.map((e) => ({ ...e, values: { ...e.values } })) : [blank(playerId)],
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [copyFrom, setCopyFrom] = useState<Entry | null>(null);

  const set = (uid: string, key: string, v: FormValue) =>
    setDraft((d) => d.map((e) => (e.uid === uid ? { ...e, values: { ...e.values, [key]: v } } : e)));

  const remove = (e: Entry) =>
    setDraft((d) => (e.id ? d.map((x) => (x.uid === e.uid ? { ...x, deleted: !x.deleted } : x)) : d.filter((x) => x.uid !== e.uid)));

  const done = () => {
    const errs: Record<string, string> = {};
    let firstId: string | null = null;
    for (const e of draft) {
      if (e.deleted) continue;
      const missing = fields.filter((f) => f.required && isBlank(e.values[f.key]));
      if (missing.length) {
        errs[e.uid] = `Falta: ${missing.map((f) => f.label).join(", ")}.`;
        firstId ??= `${e.uid}-${missing[0].key}`;
      }
    }
    setErrors(errs);
    if (firstId) {
      document.getElementById(firstId)?.focus();
      return;
    }
    onDone(draft);
  };

  const visibleIdx = (e: Entry) => draft.filter((x) => !x.deleted).indexOf(e) + 1;

  return (
    <Modal open title={playerName} onClose={onClose} fullScreenOnMobile>
      <div className={styles.modalBody}>
        {draft.map((e) => {
          const name = String(e.values[titleKey] ?? "");
          const risk = riskField ? RISK[(riskField.option_risk?.[String(e.values[riskField.key] ?? "")] ?? "").toUpperCase()] : undefined;
          const errId = `${e.uid}-error`;
          if (e.deleted) {
            return (
              <div key={e.uid} className={styles.cardDeleted}>
                <span><s>{name || "Registro"}</s> · se quita al guardar</span>
                <button type="button" className={styles.linkBtn} onClick={() => remove(e)}>Deshacer</button>
              </div>
            );
          }
          return (
            <fieldset
              key={e.uid}
              className={styles.card}
              aria-invalid={errors[e.uid] ? true : undefined}
              aria-describedby={errors[e.uid] ? errId : undefined}
            >
              <legend className={styles.cardTitle}>
                {e.id ? "Indicación" : "Nueva indicación"} {visibleIdx(e)}
                {risk && (
                  <span className={`${styles.riskTag} ${styles[risk.tone]}`}>
                    <span className={`${styles.dot} ${styles[risk.tone]}`} aria-hidden="true" /> WADA: {risk.label}
                  </span>
                )}
              </legend>
              <div className={styles.grid}>
                {fields.map((f) => (
                  <div key={f.key} className={f.type === "text" && f.multiline ? styles.wide : undefined}>
                    <FieldInput
                      field={f}
                      idPrefix={e.uid}
                      value={e.values[f.key] ?? null}
                      onChange={(v) => set(e.uid, f.key, v)}
                    />
                  </div>
                ))}
              </div>
              {errors[e.uid] && <p id={errId} className={styles.cardError} role="alert">{errors[e.uid]}</p>}
              <div className={styles.cardActions}>
                <button type="button" className={styles.linkBtn} onClick={() => setCopyFrom(e)}>
                  Copiar a otros jugadores
                </button>
                <button type="button" className={styles.dangerBtn} onClick={() => remove(e)}>
                  {e.id ? "Quitar" : "Eliminar"}
                </button>
              </div>
            </fieldset>
          );
        })}

        <button type="button" className={styles.addBtn} onClick={() => setDraft((d) => [...d, blank(playerId)])}>
          + Agregar otra
        </button>

        <div className={styles.modalActions}>
          <button type="button" className={styles.cancel} onClick={onClose}>Cancelar</button>
          <button type="button" className={styles.save} onClick={done}>Listo</button>
        </div>
      </div>

      {copyFrom && (
        <CopyModal
          players={players.filter((p) => p.id !== playerId)}
          label={String(copyFrom.values[titleKey] ?? "") || "esta indicación"}
          onClose={() => setCopyFrom(null)}
          onCopy={(ids) => {
            onCopy({ ...copyFrom.values }, ids);
            setCopyFrom(null);
          }}
        />
      )}
    </Modal>
  );
}

function CopyModal({
  players, label, onClose, onCopy,
}: { players: BoardPlayer[]; label: string; onClose: () => void; onCopy: (ids: string[]) => void }) {
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [q, setQ] = useState("");
  const list = players.filter((p) => `${p.first_name} ${p.last_name}`.toLowerCase().includes(q.trim().toLowerCase()));
  const toggle = (id: string) =>
    setPicked((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  return (
    <Modal open title={`Copiar ${label}`} onClose={onClose} fullScreenOnMobile>
      <div className={styles.modalBody}>
        <p className={styles.hint}>Se agrega la misma indicación (con su cantidad, dosis y fechas) a cada jugador marcado.</p>
        <div className={styles.copyTools}>
          <input
            type="search"
            className={styles.search}
            placeholder="Buscar jugador…"
            aria-label="Buscar jugador"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <button type="button" className={styles.linkBtn} onClick={() => setPicked(new Set(list.map((p) => p.id)))}>
            Marcar todos
          </button>
          <button type="button" className={styles.linkBtn} onClick={() => setPicked(new Set())}>Ninguno</button>
        </div>
        <ul className={styles.copyList}>
          {list.map((p) => (
            <li key={p.id}>
              <label className={styles.copyItem}>
                <input type="checkbox" checked={picked.has(p.id)} onChange={() => toggle(p.id)} />
                {p.first_name} {p.last_name}
              </label>
            </li>
          ))}
        </ul>
        <div className={styles.modalActions}>
          <button type="button" className={styles.cancel} onClick={onClose}>Cancelar</button>
          <button type="button" className={styles.save} disabled={picked.size === 0} onClick={() => onCopy([...picked])}>
            Copiar a {picked.size} {picked.size === 1 ? "jugador" : "jugadores"}
          </button>
        </div>
      </div>
    </Modal>
  );
}

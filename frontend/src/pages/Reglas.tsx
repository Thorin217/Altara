import { useState } from "react";
import { api } from "../api/client";
import type { PublicationRule } from "../api/types";
import { useAuth } from "../components/auth";
import { useRuns } from "../components/runs";
import RuleBuilder from "../components/RuleBuilder";
import { Chip, Icon, LoadState, Modal, Toggle, formatDateTime, useLoad } from "../components/ui";

const EFFECT: Record<PublicationRule["effect"], [Parameters<typeof Chip>[0]["tone"], string, string]> = {
  bloquea: ["warn", "alert", "Envía a revisión"],
  corrige: ["info", "swap", "Corrige con trazabilidad"],
  controla: ["neutro", "shield", "Descarta lo no respaldado"],
  informa: ["neutro", "dot", "Informa"],
  sin_aplicar: ["warn", "alert", "Sin control automático"],
};

const KIND_SHORT: Record<string, string> = { rango: "Rango", obligatorio: "Obligatorio", prohibidas: "Palabras", permitidos: "Valores", ia: "IA" };

export default function Reglas() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const { data, error, loading, setData } = useLoad(api.rules);
  const [changed, setChanged] = useState(false);
  const [editing, setEditing] = useState<PublicationRule | null>(null);
  const [history, setHistory] = useState<PublicationRule | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const catalog = useLoad(api.rulesCatalog);
  const [building, setBuilding] = useState<PublicationRule | "new" | null>(null);
  const [removing, setRemoving] = useState<PublicationRule | null>(null);

  function replace(rule: PublicationRule) {
    setData((prev) => prev?.some((r) => r.rule_id === rule.rule_id)
      ? prev.map((r) => (r.rule_id === rule.rule_id ? rule : r))
      : [...(prev ?? []), rule]);
    setChanged(true);
  }

  async function remove(rule: PublicationRule) {
    setErr(null);
    try {
      await api.deleteRule(rule.rule_id);
      setData((prev) => prev?.filter((r) => r.rule_id !== rule.rule_id) ?? null);
      setChanged(true);
      setRemoving(null);
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  async function toggle(r: PublicationRule, active: boolean) {
    setErr(null);
    try {
      replace(await api.updateRule(r.rule_id, { active }));
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  const activeCount = data?.filter((r) => r.active).length ?? 0;

  function renderCard(r: PublicationRule) {
            const [tone, icon, label] = EFFECT[r.effect];
            return (
              <article className={`rule${r.active ? "" : " off"}`} key={r.rule_id}>
                <div className="rule-head">
                  <span className="rule-id">{r.rule_id}</span>
                  <h2>{r.topic}</h2>
                  <Chip tone={r.active ? tone : "neutro"} icon={r.active ? icon : "dot"}>{r.active ? label : "Desactivada"}</Chip>
                  {r.kind !== "sistema" && <span className={`kind-tag${r.kind === "ia" ? " ia" : ""}`} title={r.kind_label}>{r.kind === "ia" && <Icon name="spark" size={12} />}{KIND_SHORT[r.kind]}</span>}
                  <span className="grow" />
                  {r.locked
                    ? <span className="muted small row" style={{ gap: 6 }} title="Sostiene la trazabilidad"><Icon name="lock" size={14} />Siempre activa</span>
                    : <Toggle checked={r.active} disabled={!isAdmin} label={`${r.active ? "Desactivar" : "Activar"} ${r.rule_id}`} onChange={(v) => toggle(r, v)} />}
                </div>
                <p className="rule-text">{r.text}</p>
                <p className="muted rule-how">{r.application}</p>
                {r.params.length > 0 && <Params rule={r} editable={isAdmin} onSaved={replace} />}
                <div className="rule-foot">
                  <span className="muted small">
                    {r.updated_at ? <>{r.kind === "sistema" ? "Modificada" : "Actualizada"} por {r.updated_by} · {formatDateTime(r.updated_at)}</> : "Regla del paquete de Arcadia, sin cambios"}
                  </span>
                  <span className="row" style={{ gap: 6 }}>
                    {r.updated_at && <button type="button" className="btn btn-sm" onClick={() => setHistory(r)}><Icon name="clock" size={14} />Historial</button>}
                    {isAdmin && r.kind === "sistema" && <button type="button" className="btn btn-sm" onClick={() => setEditing(r)}><Icon name="edit" size={14} />Editar texto</button>}
                    {isAdmin && r.kind !== "sistema" && <button type="button" className="btn btn-sm" disabled={!catalog.data} onClick={() => setBuilding(r)}><Icon name="edit" size={14} />Editar</button>}
                  </span>
                </div>
              </article>
            );
            }


  return (
    <>
      <div className="page-head">
        <div>
          <h1>Reglas de contenido</h1>
          <p className="muted">Condiciones que debe cumplir cada producto antes de publicarse.</p>
        </div>
        <div className="row" style={{ gap: 10 }}>
          {data && <span className="pill">{activeCount} de {data.length} activas</span>}
          {isAdmin && <button type="button" className="btn btn-primary" disabled={!catalog.data} onClick={() => setBuilding("new")}><Icon name="plus" size={16} />Nueva regla</button>}
        </div>
      </div>
      {!isAdmin && <div className="hint"><Icon name="lock" size={16} /> Solo un administrador puede cambiar las reglas.</div>}
      {changed && <ReprocessHint />}
      {err && <div className="error" role="alert">{err}</div>}
      <LoadState loading={loading} error={error} />
      {data && (
        <>
          <RuleSection title="Reglas propias" sub="Creadas por Arcadia en Altara"
            empty={isAdmin ? "Aún no hay reglas propias. Crea una con «Nueva regla»: rangos, datos obligatorios, palabras prohibidas, valores permitidos o una regla en lenguaje natural." : "Aún no hay reglas propias."}>
            {data.filter((r) => r.kind !== "sistema").map(renderCard)}
          </RuleSection>
          <RuleSection title="Reglas base" sub="Del manual de publicación de Arcadia">
            {data.filter((r) => r.kind === "sistema").map(renderCard)}
          </RuleSection>
        </>
      )}
      {building && catalog.data && (
        <RuleBuilder catalog={catalog.data} rule={building === "new" ? undefined : building} onClose={() => setBuilding(null)}
          onSaved={(r) => { replace(r); setBuilding(null); }}
          onDelete={building !== "new" ? () => { setRemoving(building); setBuilding(null); } : undefined} />
      )}
      {removing && (
        <Modal title={`Eliminar ${removing.rule_id}`} onClose={() => setRemoving(null)} footer={
          <>
            <button type="button" className="btn" onClick={() => setRemoving(null)}>Cancelar</button>
            <button type="button" className="btn btn-danger" onClick={() => remove(removing)}>Eliminar regla</button>
          </>
        }>
          <p>«{removing.topic}» deja de aplicarse en el próximo procesamiento. Los productos ya procesados conservan su resultado. Si solo quieres pausarla, desactívala.</p>
        </Modal>
      )}
      {editing && <EditText rule={editing} onClose={() => setEditing(null)} onSaved={(r) => { replace(r); setEditing(null); }} />}
      {history && <History rule={history} onClose={() => setHistory(null)} />}
    </>
  );
}

function RuleSection({ title, sub, empty, children }: { title: string; sub: string; empty?: string; children: React.ReactNode[] }) {
  return (
    <section className="rule-section">
      <div className="rule-section-head"><h2>{title}</h2><span className="muted small">{sub} · {children.length}</span></div>
      {children.length ? <div className="rules">{children}</div> : <div className="hint">{empty}</div>}
    </section>
  );
}

function ReprocessHint() {
  const { start, active, llm } = useRuns();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function go() {
    setBusy(true);
    try {
      await start(undefined, llm.available ? "llm" : "no-llm");
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="banner banner-info" role="status">
      <Icon name="refresh" size={18} />
      <span><b>Los cambios se aplican en el próximo procesamiento.</b> Los productos ya procesados conservan el resultado anterior. {err}</span>
      <button type="button" className="btn btn-sm btn-primary" onClick={go} disabled={busy || !!active}>
        <Icon name="play" size={14} />{active ? "Procesando…" : "Reprocesar paquete activo"}
      </button>
    </div>
  );
}

function Params({ rule, editable, onSaved }: { rule: PublicationRule; editable: boolean; onSaved: (r: PublicationRule) => void }) {
  const initial = Object.fromEntries(rule.params.map((p) => [p.key, String(p.value ?? "")]));
  const [values, setValues] = useState<Record<string, string>>(initial);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const dirty = rule.params.some((p) => values[p.key] !== String(p.value ?? ""));

  async function save() {
    setBusy(true);
    setErr(null);
    try {
      onSaved(await api.updateRule(rule.rule_id, { params: Object.fromEntries(Object.entries(values).map(([k, v]) => [k, Number(v)])) }));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="params">
      {rule.params.map((p) => (
        <div className="field" key={p.key}>
          <label htmlFor={`${rule.rule_id}-${p.key}`}>{p.label}</label>
          <div className="input-unit">
            <input id={`${rule.rule_id}-${p.key}`} type="number" inputMode="decimal" min={p.min} max={p.max} step="any"
              value={values[p.key]} disabled={!editable} onChange={(e) => setValues({ ...values, [p.key]: e.target.value })} />
            <span>{p.unit}</span>
          </div>
        </div>
      ))}
      {editable && dirty && (
        <div className="row" style={{ gap: 6, alignSelf: "flex-end" }}>
          <button type="button" className="btn btn-sm" onClick={() => setValues(initial)} disabled={busy}>Descartar</button>
          <button type="button" className="btn btn-sm btn-primary" onClick={save} disabled={busy}>{busy ? "Guardando…" : "Guardar"}</button>
        </div>
      )}
      {err && <div className="error" role="alert" style={{ flexBasis: "100%" }}>{err}</div>}
    </div>
  );
}

function EditText({ rule, onClose, onSaved }: { rule: PublicationRule; onClose: () => void; onSaved: (r: PublicationRule) => void }) {
  const [text, setText] = useState(rule.text);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function save() {
    if (!text.trim()) return setErr("La regla no puede quedar vacía.");
    setBusy(true);
    try {
      onSaved(await api.updateRule(rule.rule_id, { text }));
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <Modal title={`${rule.rule_id} · ${rule.topic}`} onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Cancelar</button>
        <button type="button" className="btn btn-primary" onClick={save} disabled={busy || text.trim() === rule.text}>{busy ? "Guardando…" : "Guardar"}</button>
      </>
    }>
      <div className="field">
        <label htmlFor="rule-text">Qué exige la regla</label>
        <textarea id="rule-text" rows={4} value={text} onChange={(e) => setText(e.target.value)} />
      </div>
      <p className="muted small">El texto es la política que leen los revisores. El control automático de la regla no cambia con el texto: para eso están sus parámetros y el interruptor de activación.</p>
      {err && <div className="error" role="alert">{err}</div>}
    </Modal>
  );
}

function History({ rule, onClose }: { rule: PublicationRule; onClose: () => void }) {
  const { data, loading, error } = useLoad(() => api.ruleHistory(rule.rule_id), [rule.rule_id]);
  return (
    <Modal title={`Historial de ${rule.rule_id}`} onClose={onClose}>
      <LoadState loading={loading} error={error} />
      <ol className="timeline">
        {data?.map((c, i) => (
          <li key={i}>
            <b>{c.change}</b>
            <span className="muted small">{c.user} · {formatDateTime(c.ts)}</span>
          </li>
        ))}
      </ol>
    </Modal>
  );
}

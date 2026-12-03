import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { AttributeValue, FilledValue, ProductRecord } from "../api/types";
import {
  AttrChip, Chip, Confidence, EvidenceQuote, Icon, LoadState, REASON_LABEL, SOURCE_LABEL, StatusChip, formatDate, useAttributeSpecs,
  useLoad,
} from "../components/ui";
import { useAuth } from "../components/auth";

const fmt = (a: AttributeValue) =>
  typeof a.value === "boolean" ? (a.value ? "Sí" : "No")
    : `${a.value}${a.unit ? ` ${a.unit}` : ""}${a.complement ? ` ${a.complement}` : ""}`;

const DECISION: Record<string, string> = { aprobar: "Aprobó", rechazar: "Rechazó", editar: "Guardó cambios" };
const DECIDED: Record<string, string> = { aprobar: "Aprobado", rechazar: "Rechazado", editar: "Edición guardada" };

export default function Detalle() {
  const { id = "" } = useParams();
  const { data: r, error, loading, setData } = useLoad(() => api.record(id), [id]);
  const label = useAttributeSpecs();

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <Link to="/bandeja" className="row" style={{ gap: 4 }}><Icon name="left" size={16} />Bandeja de revisión</Link>
        {r?.queue && r.queue.position > 0 && (
          <div className="row queue-nav">
            <span className="muted small">{r.queue.position} de {r.queue.total} en revisión</span>
            <Link className={`btn btn-sm${r.queue.prev ? "" : " disabled"}`} to={r.queue.prev ? `/productos/${r.queue.prev}` : "#"} aria-label="Anterior"><Icon name="left" size={14} /></Link>
            <Link className={`btn btn-sm${r.queue.next ? "" : " disabled"}`} to={r.queue.next ? `/productos/${r.queue.next}` : "#"} aria-label="Siguiente"><Icon name="right" size={14} /></Link>
          </div>
        )}
      </div>
      <LoadState loading={loading} error={error} />
      {r && (
        <>
          <header className="stack">
            <div className="row"><span className="cell-id">{r.product_id}</span><StatusChip status={r.status} />
              {r.human_decision && <Chip tone="neutro" icon="shield">{DECIDED[r.human_decision.decision]} por {r.human_decision.user}</Chip>}</div>
            <h1>{r.suggested_title}</h1>
            <div className="muted">
              SKU {r.sku} · {r.brand} {r.model} · {r.supplier_info?.id
                ? <Link to={`/proveedores/${r.supplier_info.id}`}>{r.supplier}</Link> : r.supplier}
            </div>
            <div className="row">
              <span>{r.category_path}</span>
              {r.category_changed && <Chip tone="info" icon="swap">Reclasificado desde «{r.supplier_category}»</Chip>}
              {r.category_changed && <RememberMap r={r} />}
            </div>
            <div className="muted small">Categoría según {r.category_evidence}</div>
          </header>

          {r.reasons.length > 0 && (
            <section className="attention" aria-labelledby="att">
              <h2 id="att">Requiere tu atención</h2>
              <ul>
                {r.reasons.map((x, i) => (
                  <li key={i}>
                    <span className="rule-tag">{x.rule}</span>
                    <div><b>{REASON_LABEL[x.code] ?? x.code}</b><div>{x.message}</div></div>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {!r.source_docs.some((d) => d.toLowerCase().endsWith(".pdf")) && (
            <div className="hint row" style={{ justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
              <span><b>Este producto no tiene ficha técnica.</b> Si el proveedor la envía después, agrégala al paquete y se reprocesa conservando lo ya revisado.</span>
              <Link className="btn btn-sm" to="/cargas?agregar=1"><Icon name="plus" size={14} />Agregar documentos</Link>
            </div>
          )}
          {r.conflicts.filter((c) => !c.resolved).map((c) => <ConflictCard key={c.attribute} c={c} label={label(c.attribute)} />)}

          <section className="card">
            <div className="card-head"><h2>Atributos</h2><span className="muted">Ningún dato sin su fuente</span></div>
            {r.attributes.map((a) => <AttrRow key={a.name + String(a.value)} a={a} label={label(a.name)} />)}
            {r.missing_required.map((m) => {
              const unit = r.reasons.find((x) => x.code === "UNIDAD_SIN_CONVERSION" && x.attribute === m);
              const filled = r.filled_values?.[m];
              return (
                <details className="attr" key={m}>
                  <summary>
                    <b>{label(m)}</b>
                    {filled
                      ? <span><b>{filled.value}</b><span className="muted"> · {filled.source_label} · {filled.user}</span></span>
                      : <span className="muted">{unit ? unit.message.replace(/^[^:]+:\s*/, "").split(", pero")[0] : "No disponible en las fuentes"}</span>}
                    {filled
                      ? <Chip tone="info" icon="edit">Completado por revisor</Chip>
                      : <Chip tone="warn" icon="alert">{unit ? "Sin conversión" : "Faltante"}</Chip>}
                    <span />
                  </summary>
                  <div className="attr-body">
                    <p className="muted" style={{ margin: 0 }}>
                      {unit
                        ? <>{unit.message} <Link to="/catalogo/taxonomia?vista=unidades">Revisar en Unidades</Link></>
                        : "Atributo obligatorio. Ninguna fuente del paquete lo menciona; Altara no inventó ningún valor."}
                    </p>
                    <FillForm r={r} attr={m} label={label(m)} filled={filled} onSaved={setData} />
                  </div>
                </details>
              );
            })}
          </section>

          <section className="card stack">
            <h2>Título y descripción</h2>
            <div><span className="muted">Título sugerido ({r.suggested_title.length}/90)</span><div><b>{r.suggested_title}</b></div></div>
            <div><span className="muted">Título del proveedor</span><div>{r.supplier_title}</div></div>
            <div><span className="muted">Descripción</span><p style={{ margin: 0 }}>{r.description}</p></div>
          </section>

          {r.notes.length > 0 && (
            <section className="card"><h2>Notas</h2><ul>{r.notes.map((n, i) => <li key={i}>{n}</li>)}</ul></section>
          )}

          <section className="card stack">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h2>Fuentes y confianza</h2><Confidence value={r.confidence} />
            </div>
            {r.confidence_factors.length > 0 && (
              <ul className="factors">{r.confidence_factors.map((f) => <li key={f}>{f}</li>)}</ul>
            )}
            <div className="row">{r.source_docs.map((d) => <Chip key={d} tone="neutro" icon="doc">{d}</Chip>)}</div>
            {r.invalid_evidence_count > 0 && (
              <div className="muted" style={{ fontSize: 13 }}>
                {r.invalid_evidence_count} {r.invalid_evidence_count === 1 ? "dato descartado" : "datos descartados"} por no aparecer en el documento citado.
              </div>
            )}
          </section>

          <DecisionPanel r={r} onSaved={setData} label={label} />
          <AuditLog r={r} label={label} />
          <p className="muted small">
            {r.mode === "llm" ? `Extraído con IA (${r.llm_usage.model}) · ${r.llm_usage.input_tokens + r.llm_usage.output_tokens} tokens · USD ${r.llm_usage.cost_usd.toFixed(4)}` : "Extraído por reglas, sin IA"}
          </p>
        </>
      )}
    </>
  );
}

function AttrRow({ a, label }: { a: AttributeValue; label: string }) {
  const sources = [...new Set(a.evidence.map((e) => SOURCE_LABEL[e.source_type]))].join(" · ");
  return (
    <details className="attr">
      <summary>
        <b>{label}</b>
        <span>
          {a.status === "corregido_por_aclaracion" && a.source_value && <><span className="strike">{a.source_value}</span> → </>}
          {a.status === "convertido" && a.source_value && <span className="muted">{a.source_value} → </span>}
          <b>{fmt(a)}</b> <span className="muted" style={{ fontSize: 13 }}>· {sources}</span>
        </span>
        <AttrChip status={a.status} />
        <span className="chev"><Icon name="chev" size={18} /></span>
      </summary>
      <div className="attr-body">
        {a.correction_note && <div><b>Por qué cambió:</b> {a.correction_note}</div>}
        {a.conversion && <div><b>Conversión:</b> {a.conversion}</div>}
        {a.evidence.map((e, i) => <EvidenceQuote key={i} e={e} />)}
      </div>
    </details>
  );
}

function ConflictCard({ c, label }: { c: ProductRecord["conflicts"][number]; label: string }) {
  return (
    <section className="card" id={`conflicto-${c.attribute}`}>
      <div className="card-head">
        <h2>Conflicto: {label}</h2>
        <Chip tone="warn" icon="alert">Sin resolver</Chip>
      </div>
      <p className="muted" style={{ margin: 0 }}>Dos fuentes dan valores distintos. Decide en el panel de decisión o déjalo escalado al proveedor.</p>
      <div className="conflict-grid">
        {c.candidates.map((cand, i) => (
          <div className="candidate" key={i}>
            <span className="muted">{[...new Set(cand.evidence.map((e) => SOURCE_LABEL[e.source_type]))].join(" · ")}</span>
            <span className="candidate-value">{fmt(cand)}</span>
            {cand.evidence.map((e, j) => (
              <div key={j}>
                <q>{e.quote}</q>
                <div className="muted" style={{ fontSize: 13 }}>{e.doc_id} · {e.location}{e.doc_date ? ` · ${formatDate(e.doc_date)}` : ""}</div>
              </div>
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}

const FILL_SOURCES: [string, string][] = [
  ["correo", "Correo del proveedor"], ["llamada", "Llamada con el proveedor"], ["fabricante", "Sitio o manual del fabricante"],
  ["producto", "Producto físico o empaque"], ["otro", "Otra fuente"],
];

/** El revisor completa un dato que ninguna fuente trae. Queda en la bitácora con su fuente; no se inventa: se declara. */
function FillForm({ r, attr, label, filled, onSaved }: {
  r: ProductRecord; attr: string; label: string; filled?: FilledValue; onSaved: (r: ProductRecord) => void;
}) {
  const [open, setOpen] = useState(!filled);
  const [value, setValue] = useState(filled?.value ?? "");
  const [source, setSource] = useState(filled?.source ?? "");
  const [note, setNote] = useState(filled?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (filled && !open) {
    return (
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <span className="small">Fuente: <b>{filled.source_label}</b>{filled.note && <> · «{filled.note}»</>} · {filled.user}{filled.ts && ` · ${new Date(filled.ts).toLocaleString("es")}`}</span>
        <button type="button" className="btn btn-sm" onClick={() => setOpen(true)}><Icon name="edit" size={14} />Cambiar</button>
      </div>
    );
  }
  async function save() {
    setBusy(true);
    setErr(null);
    try {
      onSaved(await api.decide(r.product_id, { decision: "editar", comment: "", chosen_values: {},
                                                filled_values: { [attr]: { value, source, note } } }));
      setOpen(false);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="fill-form">
      <div className="builder-row">
        <div className="field grow">
          <label htmlFor={`fv-${attr}`}>{label}</label>
          <input id={`fv-${attr}`} value={value} placeholder="Valor confirmado" onChange={(e) => setValue(e.target.value)} />
        </div>
        <div className="field grow">
          <label htmlFor={`fs-${attr}`}>¿De dónde sale?</label>
          <select id={`fs-${attr}`} value={source} onChange={(e) => setSource(e.target.value)}>
            <option value="">Elige la fuente…</option>
            {FILL_SOURCES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
      </div>
      <div className="field">
        <label htmlFor={`fn-${attr}`}>Nota{source === "otro" ? "" : " (opcional)"}</label>
        <input id={`fn-${attr}`} value={note} placeholder="p. ej. Respuesta del proveedor del 3 de diciembre" onChange={(e) => setNote(e.target.value)} />
      </div>
      {err && <div className="error" role="alert">{err}</div>}
      <div className="row" style={{ gap: 8, justifyContent: "flex-end" }}>
        {filled && <button type="button" className="btn btn-sm" onClick={() => setOpen(false)}>Cancelar</button>}
        <button type="button" className="btn btn-sm btn-primary" disabled={busy || !value.trim() || !source} onClick={save}>
          <Icon name="check" size={14} />Guardar dato
        </button>
      </div>
      <span className="muted small">Queda en la bitácora a tu nombre, con la fuente que indiques.</span>
    </div>
  );
}

function AuditLog({ r, label }: { r: ProductRecord; label: (n: string) => string }) {
  const h = r.history ?? [];
  if (!h.length) return null;
  return (
    <section className="card">
      <div className="card-head"><h2>Bitácora</h2><span className="muted">{h.length} registro{h.length === 1 ? "" : "s"}</span></div>
      <ol className="audit">
        {h.map((d, i) => (
          <li key={i}>
            <span className="audit-dot" />
            <div>
              <div><b>{d.user}</b> · {d.decision === "editar" && Object.keys(d.filled_values ?? {}).length ? "completó datos" : DECISION[d.decision].toLowerCase()}
                <span className="muted small"> · {new Date(d.ts).toLocaleString("es")}</span></div>
              {Object.entries(d.filled_values ?? {}).map(([k, f]) => (
                <div key={k} className="small">{label(k)} = <b>{f.value}</b> · {f.source_label}{f.note && <> · «{f.note}»</>}</div>
              ))}
              {Object.entries(d.chosen_values ?? {}).map(([k, v]) => (
                <div key={k} className="small">{label(k)}: eligió <b>{v}</b> entre las fuentes en conflicto</div>
              ))}
              {d.comment && <div className="small muted">«{d.comment}»</div>}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

function DecisionPanel({ r, onSaved, label }: { r: ProductRecord; onSaved: (r: ProductRecord) => void; label: (n: string) => string }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [comment, setComment] = useState("");
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const open = r.conflicts.filter((c) => !c.resolved);

  async function send(decision: "aprobar" | "rechazar" | "editar", next = false) {
    if (decision === "rechazar" && !comment.trim()) {
      setErr("Escribe el motivo del rechazo para el proveedor.");
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      const saved = await api.decide(r.product_id, { decision, comment, chosen_values: chosen });
      setComment("");
      if (next && saved.queue?.next) navigate(`/productos/${saved.queue.next}`);
      else onSaved(saved);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card stack" aria-labelledby="dec">
      <h2 id="dec">Decisión</h2>
      {r.human_decision && (
        <div className="muted">
          Última decisión: <b>{DECIDED[r.human_decision.decision]}</b> por {r.human_decision.user} · {new Date(r.human_decision.ts).toLocaleString("es")}
          {r.human_decision.comment && <> · «{r.human_decision.comment}»</>}
        </div>
      )}
      {open.map((c) => (
        <div className="field" key={c.attribute}>
          <label htmlFor={`ch-${c.attribute}`}>Valor elegido para {label(c.attribute).toLowerCase()}</label>
          <select id={`ch-${c.attribute}`} value={chosen[c.attribute] ?? ""}
            onChange={(e) => setChosen({ ...chosen, [c.attribute]: e.target.value })}>
            <option value="">Dejar escalado al proveedor</option>
            {c.candidates.map((cand, i) => <option key={i} value={String(cand.value)}>{fmt(cand)}</option>)}
          </select>
        </div>
      ))}
      <div className="field">
        <label htmlFor="dec-com">Comentario</label>
        <input id="dec-com" value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Opcional al aprobar; obligatorio al rechazar" />
      </div>
      {err && <div className="error">{err}</div>}
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div className="row">
          <button className="btn btn-primary" disabled={busy} onClick={() => send("aprobar")}><Icon name="check" size={18} />Aprobar</button>
          {r.queue?.next && <button className="btn" disabled={busy} onClick={() => send("aprobar", true)}>Aprobar y seguir<Icon name="right" size={16} /></button>}
          {open.length > 0 && <button className="btn" disabled={busy} onClick={() => send("editar")}>Guardar sin decidir</button>}
          <button className="btn btn-danger" disabled={busy} onClick={() => send("rechazar")}>Rechazar</button>
        </div>
        {user && <span className="muted" style={{ fontSize: 13 }}>Se registrará a nombre de {user.name}</span>}
      </div>
    </section>
  );
}

function RememberMap({ r }: { r: ProductRecord }) {
  const [state, setState] = useState<"idle" | "busy" | "done">(
    r.supplier_info?.category_map === r.category_id ? "done" : "idle");
  const [err, setErr] = useState<string | null>(null);
  if (state === "done") {
    return <span className="muted small row" style={{ gap: 4 }}><Icon name="check" size={14} />Equivalencia guardada para {r.supplier}</span>;
  }
  async function save() {
    setState("busy");
    try {
      await api.saveCategoryMap(r.supplier, r.supplier_category, r.category_id);
      setState("done");
    } catch (e) {
      setErr((e as Error).message);
      setState("idle");
    }
  }
  const leaf = r.category_path.split(" › ").pop();
  return (
    <>
      <button type="button" className="btn btn-sm" onClick={save} disabled={state === "busy"}
        title={`En los próximos envíos de ${r.supplier}, «${r.supplier_category}» se tomará como ${leaf}`}>
        <Icon name="check" size={14} />Recordar: «{r.supplier_category}» = {leaf}
      </button>
      {err && <span className="error small">{err}</span>}
    </>
  );
}

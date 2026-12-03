import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { UnitConversionRow, UnitInfo, UnitsData } from "../api/types";
import { WordsInput } from "./TaxonomyEditors";
import { Chip, Icon, Modal } from "./ui";

const fmt = (x: number) => (Math.abs(x) >= 0.001 ? Number(x.toPrecision(6)).toString() : x.toExponential(3));

function Check({ c }: { c: UnitConversionRow }) {
  if (c.check === "coincide") return <Chip tone="ok" icon="check">Coincide con la referencia</Chip>;
  if (c.check === "difiere") return <Chip tone="warn" icon="alert">La referencia es {fmt(c.reference!)}</Chip>;
  return <Chip tone="neutro">Sin referencia: verifica el factor</Chip>;
}

function Example({ c }: { c: UnitConversionRow }) {
  const e = c.example;
  if (!e?.value) return null;
  return (
    <p className="small" style={{ margin: 0 }}>
      {e.product_id && <Link to={`/productos/${e.product_id}`} className="mono">{e.product_id}</Link>} · {e.doc} indica <b>«{e.value}»</b>
      {c.occurrences > 1 && <span className="muted"> · aparece en {c.occurrences} valores</span>}
    </p>
  );
}

function Proposal({ c, isAdmin, onDone }: { c: UnitConversionRow; isAdmin: boolean; onDone: () => void }) {
  const [factor, setFactor] = useState(c.factor ? String(c.factor) : "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const n = Number(factor.replace(",", "."));
  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      onDone();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <div className="proposal">
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <div className="row" style={{ gap: 10 }}>
          <span className="conv">{c.from_unit} <Icon name="right" size={14} /> {c.to_unit}</span>
          {c.alias && <span className="muted small">escrita «{c.alias}»</span>}
        </div>
        {c.source === "ia" ? <Chip tone="info" icon="spark">Propuesta por IA</Chip> : <Chip tone="neutro">Detectada al procesar</Chip>}
      </div>
      <Example c={c} />
      {c.rationale && <p className="muted small" style={{ margin: 0 }}>{c.rationale}</p>}
      <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
        <label className="factor">
          <span>1 {c.from_unit} =</span>
          <input inputMode="decimal" value={factor} disabled={!isAdmin} placeholder="factor" aria-label="Factor"
            onChange={(e) => setFactor(e.target.value)} />
          <span>{c.to_unit}</span>
        </label>
        {c.factor > 0 && String(c.factor) === factor && <Check c={c} />}
        {n > 0 && c.example?.value && <span className="muted small">→ {c.example.value} ≈ {fmt(parseFloat(c.example.value) * n)} {c.to_unit}</span>}
      </div>
      {err && <div className="error" role="alert">{err}</div>}
      {isAdmin && (
        <div className="row" style={{ gap: 8, justifyContent: "flex-end" }}>
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => act(() => api.deleteConversion(c.id))}>Descartar</button>
          <button type="button" className="btn btn-sm btn-primary" disabled={busy || !(n > 0)} onClick={() => act(() => api.saveConversion(c.id, n))}>
            <Icon name="check" size={14} />Aprobar y aplicar
          </button>
        </div>
      )}
    </div>
  );
}

function ConversionEditor({ conv, units, onClose, onSaved }: {
  conv?: UnitConversionRow; units: UnitInfo[]; onClose: () => void; onSaved: () => void;
}) {
  const [src, setSrc] = useState(conv?.from_unit ?? "");
  const [dst, setDst] = useState(conv?.to_unit ?? "");
  const [factor, setFactor] = useState(conv ? String(conv.factor) : "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const n = Number(factor.replace(",", "."));
  async function save() {
    setBusy(true);
    setErr(null);
    try {
      if (conv) await api.saveConversion(conv.id, n);
      else await api.createConversion(src, dst, n);
      onSaved();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <Modal title={conv ? `Conversión ${conv.from_unit} → ${conv.to_unit}` : "Nueva conversión"} onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Cancelar</button>
        <button type="button" className="btn btn-primary" onClick={save} disabled={busy || !(n > 0) || !src || !dst}>{busy ? "Guardando…" : "Guardar"}</button>
      </>
    }>
      <div className="builder">
        {!conv && (
          <div className="builder-row">
            <div className="field grow">
              <label htmlFor="cv-from">De</label>
              <select id="cv-from" value={src} onChange={(e) => setSrc(e.target.value)}>
                <option value="">Elige…</option>
                {units.map((u) => <option key={u.unit} value={u.unit}>{u.unit}</option>)}
              </select>
            </div>
            <div className="field grow">
              <label htmlFor="cv-to">A</label>
              <select id="cv-to" value={dst} onChange={(e) => setDst(e.target.value)}>
                <option value="">Elige…</option>
                {units.filter((u) => u.unit !== src).map((u) => <option key={u.unit} value={u.unit}>{u.unit}{u.attributes.length ? ` · ${u.attributes.slice(0, 2).join(", ")}` : ""}</option>)}
              </select>
            </div>
          </div>
        )}
        <label className="factor">
          <span>1 {src || "origen"} =</span>
          <input inputMode="decimal" value={factor} placeholder="factor" aria-label="Factor" onChange={(e) => setFactor(e.target.value)} />
          <span>{dst || "destino"}</span>
        </label>
        {n > 0 && src && dst && <p className="muted small" style={{ margin: 0 }}>Ejemplo: 10 {src} × {factor} = {fmt(10 * n)} {dst}. El valor original queda citado junto al convertido.</p>}
        {err && <div className="error" role="alert">{err}</div>}
      </div>
    </Modal>
  );
}

function UnitEditor({ unit, onClose, onSaved }: { unit?: UnitInfo; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(unit?.unit ?? "");
  const [aliases, setAliases] = useState<string[]>(unit?.aliases ?? []);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function save() {
    setBusy(true);
    setErr(null);
    try {
      if (unit) await api.updateUnit(unit.unit, aliases);
      else await api.createUnit(name, aliases);
      onSaved();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <Modal title={unit ? `Unidad ${unit.unit}` : "Nueva unidad"} onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Cancelar</button>
        <button type="button" className="btn btn-primary" onClick={save} disabled={busy || !name.trim()}>{busy ? "Guardando…" : "Guardar"}</button>
      </>
    }>
      <div className="builder">
        {!unit && (
          <div className="field">
            <label htmlFor="un-name">Símbolo</label>
            <input id="un-name" value={name} placeholder="p. ej. qt" onChange={(e) => setName(e.target.value)} />
          </div>
        )}
        <div className="field">
          <label htmlFor="un-aliases">Cómo se escribe en las fuentes</label>
          <WordsInput id="un-aliases" value={aliases} onChange={setAliases} placeholder="p. ej. libras" />
        </div>
        {err && <div className="error" role="alert">{err}</div>}
      </div>
    </Modal>
  );
}

export function UnitsPanel({ data, isAdmin, onChange, creating, onCloseCreate }: {
  data: UnitsData; isAdmin: boolean; onChange: () => void; creating: boolean; onCloseCreate: () => void;
}) {
  const [editConv, setEditConv] = useState<UnitConversionRow | null>(null);
  const [editUnit, setEditUnit] = useState<UnitInfo | "new" | null>(null);
  const [confirmDel, setConfirmDel] = useState<UnitConversionRow | null>(null);
  const pendingAliases = data.units.flatMap((u) => u.pending.map((p) => ({ unit: u, ...p })));
  const done = () => { setEditConv(null); setEditUnit(null); setConfirmDel(null); onCloseCreate(); onChange(); };

  return (
    <div className="stack" style={{ gap: 24 }}>
      <div className="hint">
        Las conversiones las calcula Altara con el factor aprobado y el valor original queda citado junto al convertido.
        Si una ficha trae una unidad sin conversión, el producto va a revisión con el motivo y aquí aparece la propuesta.
      </div>

      {(data.proposals.length > 0 || pendingAliases.length > 0) && (
        <section className="section">
          <div className="card-head"><h2>Por revisar · {data.proposals.length + pendingAliases.length}</h2></div>
          <div className="stack" style={{ gap: 12 }}>
            {data.proposals.map((c) => <Proposal key={c.id} c={c} isAdmin={isAdmin} onDone={onChange} />)}
            {pendingAliases.map((p) => (
              <div key={`${p.unit.unit}-${p.alias}`} className="proposal">
                <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                  <span><b>«{p.alias}»</b> se leyó como <b>{p.unit.unit}</b></span>
                  <Chip tone="info" icon="spark">Reconocida por IA</Chip>
                </div>
                {p.example && <p className="muted small" style={{ margin: 0 }}>«{p.example}»</p>}
                {isAdmin && (
                  <div className="row" style={{ gap: 8, justifyContent: "flex-end" }}>
                    <button type="button" className="btn btn-sm" onClick={async () => { await api.dismissUnitAlias(p.unit.unit, p.alias); onChange(); }}>Descartar</button>
                    <button type="button" className="btn btn-sm btn-primary" onClick={async () => { await api.updateUnit(p.unit.unit, [...p.unit.aliases, p.alias]); onChange(); }}>
                      <Icon name="check" size={14} />Agregar como forma de escribir {p.unit.unit}
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="section">
        <div className="card-head"><h2>Conversiones activas</h2></div>
        <div className="table-wrap">
          <table className="grid">
            <thead><tr><th>Conversión</th><th>Factor</th><th>Verificación</th><th>Origen</th>{isAdmin && <th />}</tr></thead>
            <tbody>
              <tr>
                <td><span className="conv">L <Icon name="right" size={14} /> ft³</span></td>
                <td className="mono">÷ {data.liters_per_ft3}</td>
                <td><Chip tone="ok" icon="check">Coincide con la referencia</Chip></td>
                <td className="small">Regla R07</td>
                {isAdmin && <td className="right"><Link className="btn btn-sm" to="/catalogo/reglas">Ajustar en R07</Link></td>}
              </tr>
              {data.conversions.map((c) => (
                <tr key={c.id}>
                  <td><span className="conv">{c.from_unit} <Icon name="right" size={14} /> {c.to_unit}</span></td>
                  <td className="mono">× {fmt(c.factor)}</td>
                  <td><Check c={c} /></td>
                  <td className="small">{c.source === "sistema" ? "Incluida" : c.source === "ia" ? `IA · aprobó ${c.approved_by}` : `Manual · ${c.approved_by}`}</td>
                  {isAdmin && (
                    <td className="right nowrap">
                      <button type="button" className="btn btn-sm" onClick={() => setEditConv(c)}><Icon name="edit" size={14} />Editar</button>{" "}
                      <button type="button" className="btn btn-sm" aria-label={`Eliminar ${c.from_unit} → ${c.to_unit}`} onClick={() => setConfirmDel(c)}><Icon name="x" size={14} /></button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="section">
        <div className="card-head">
          <h2>Unidades reconocidas</h2>
          {isAdmin && <button type="button" className="btn btn-sm" onClick={() => setEditUnit("new")}><Icon name="plus" size={14} />Nueva unidad</button>}
        </div>
        <div className="table-wrap">
          <table className="grid">
            <thead><tr><th>Unidad</th><th>Cómo se escribe en las fuentes</th><th>Atributos que la usan</th>{isAdmin && <th />}</tr></thead>
            <tbody>
              {data.units.map((u) => (
                <tr key={u.unit}>
                  <td><b>{u.unit}</b></td>
                  <td>{u.aliases.join(", ") || <span className="muted">—</span>}</td>
                  <td className="small">{u.attributes.join(", ") || <span className="muted">Ninguno</span>}</td>
                  {isAdmin && <td className="right"><button type="button" className="btn btn-sm" onClick={() => setEditUnit(u)}><Icon name="edit" size={14} />Editar</button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {(creating || editConv) && <ConversionEditor conv={editConv ?? undefined} units={data.units} onClose={() => { setEditConv(null); onCloseCreate(); }} onSaved={done} />}
      {editUnit && <UnitEditor unit={editUnit === "new" ? undefined : editUnit} onClose={() => setEditUnit(null)} onSaved={done} />}
      {confirmDel && (
        <Modal title={`Eliminar ${confirmDel.from_unit} → ${confirmDel.to_unit}`} onClose={() => setConfirmDel(null)} footer={
          <>
            <button type="button" className="btn" onClick={() => setConfirmDel(null)}>Cancelar</button>
            <button type="button" className="btn btn-primary" onClick={async () => { await api.deleteConversion(confirmDel.id); done(); }}>Eliminar</button>
          </>
        }>
          <p style={{ margin: 0 }}>Los valores en {confirmDel.from_unit} dejarán de convertirse y esos productos irán a revisión en el próximo procesamiento.</p>
        </Modal>
      )}
    </div>
  );
}

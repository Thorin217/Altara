import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { CategoryTemplate, SupplierDetail, SupplierPolicy } from "../api/types";
import { useAuth } from "../components/auth";
import { useRuns } from "../components/runs";
import { Chip, Icon, LoadState, formatDateTime, useLoad } from "../components/ui";
import { IndexBar, LevelBadge } from "./Proveedores";

const pct = (x: number) => `${Math.round(x * 100)}%`;

export default function ProveedorDetalle() {
  const { id } = useParams();
  const { version } = useRuns();
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const { data, error, loading, setData } = useLoad(() => api.supplier(Number(id)), [id, version]);
  const tax = useLoad(api.taxonomy);
  const [changed, setChanged] = useState(false);

  function update(d: SupplierDetail) {
    setData(d);
    setChanged(true);
  }
  async function refresh() {
    update(await api.supplier(Number(id)));
  }

  return (
    <>
      <Link to="/proveedores" className="row" style={{ gap: 4 }}><Icon name="left" size={16} />Proveedores</Link>
      <LoadState loading={loading && !data} error={error} />
      {data && (
        <>
          <div className="page-head">
            <div className="row" style={{ gap: 16 }}>
              <LevelBadge level={data.level} size="lg" />
              <div>
                <h1>{data.name}</h1>
                <p className="muted">
                  {data.level ? `Nivel ${data.level} · índice ${data.index}/100` : data.products ? `Menos de ${data.settings.min_products} productos: aún sin nivel` : "Sin productos procesados"}
                  {data.supervision && <> · <b className="warn-text">todos sus productos van a revisión</b></>}
                </p>
              </div>
            </div>
            <Link className="btn" to={`/bandeja?vista=todos&proveedor=${encodeURIComponent(data.name)}`}><Icon name="list" size={16} />Ver sus productos</Link>
          </div>

          {changed && (
            <div className="banner banner-info" role="status">
              <Icon name="refresh" size={18} />
              <span><b>Los cambios se aplican en el próximo procesamiento.</b> Puedes reprocesar desde Cargas.</span>
              <Link className="btn btn-sm btn-primary" to="/cargas"><Icon name="play" size={14} />Ir a Cargas</Link>
            </div>
          )}

          <div className="stat-cards">
            <Stat label="Índice de calidad" value={data.index ?? "—"}
              foot={data.level ? `Nivel ${data.level} desde ${data.level === "A" ? data.settings.level_a : data.level === "B" ? data.settings.level_b : 0}` : "Sin nivel aún"} />
            <Stat label="Aprobados sin intervención" value={data.products ? pct(data.approval_rate) : "—"}
              foot={`${data.approved ?? 0} de ${data.products} productos`} />
            <Stat label="Confianza media" value={data.products ? pct(data.avg_confidence) : "—"} foot="De la información que envió" />
            <Stat label="Rechazados por revisores" value={data.rejected ?? 0} foot={`${data.review ?? 0} enviados a revisión`} />
          </div>

          <div className="two-col">
            <section className="section">
              <div className="card-head"><h2>Qué falla en sus envíos</h2><span className="muted">Último procesamiento de cada paquete</span></div>
              <ul className="issues">
                {data.issues_detail.map((i) => {
                  const max = Math.max(1, ...data.issues_detail.map((x) => x.count));
                  return (
                    <li key={i.key} className={i.count ? "" : "zero"}>
                      <span>{i.label}</span>
                      <span className="issue-track"><span style={{ width: `${(i.count / max) * 100}%` }} /></span>
                      <b className="tnum">{i.count}</b>
                    </li>
                  );
                })}
              </ul>
            </section>
            <Policy data={data} editable={isAdmin} onSaved={update} />
          </div>

          <Equivalences data={data} taxonomy={tax.data ?? []} isAdmin={isAdmin} onChanged={refresh} />

          <section className="section">
            <div className="card-head"><h2>Evolución</h2><span className="muted">Su índice en cada procesamiento</span></div>
            {data.history.length ? (
              <div className="table-wrap flat">
                <table className="grid">
                  <thead><tr><th>#</th><th>Paquete</th><th>Procesado</th><th>Productos</th><th>Aprobados</th><th>Índice</th><th>Nivel</th></tr></thead>
                  <tbody>
                    {[...data.history].reverse().map((h) => (
                      <tr key={h.run_id}>
                        <td className="tnum">{h.run_id}</td>
                        <td>{h.package}<div className="muted small">{h.mode === "llm" ? "Con IA" : "Sin IA"}</div></td>
                        <td>{formatDateTime(h.finished_at)}</td>
                        <td className="tnum">{h.products}</td>
                        <td className="tnum">{pct(h.approval_rate)}</td>
                        <td><IndexBar value={h.index} settings={data.settings} /></td>
                        <td><LevelBadge level={h.level} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p className="muted">Aparecerá cuando se procese un paquete con productos de este proveedor.</p>}
          </section>
        </>
      )}
    </>
  );
}

function Stat({ label, value, foot }: { label: string; value: React.ReactNode; foot: React.ReactNode }) {
  return (
    <div className="stat">
      <div className="stat-top"><span>{label}</span></div>
      <div className="stat-value">{value}</div>
      <div className="stat-sub">{foot}</div>
    </div>
  );
}

function Policy({ data, editable, onSaved }: { data: SupplierDetail; editable: boolean; onSaved: (d: SupplierDetail) => void }) {
  const [policy, setPolicy] = useState<SupplierPolicy>(data.policy);
  const [notes, setNotes] = useState(data.notes);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const dirty = policy !== data.policy || notes !== data.notes;
  const help: Record<SupplierPolicy, string> = {
    auto: data.settings.review_level_c ? "Si baja a nivel C, todos sus productos van a revisión." : "Sigue las reglas de contenido; el nivel solo se informa.",
    normal: "Sigue las reglas de contenido, sea cual sea su nivel.",
    revisar_todo: "Todos sus productos van a la bandeja, aunque cumplan las reglas.",
  };
  async function save() {
    setBusy(true);
    setErr(null);
    try {
      onSaved(await api.updateSupplier(data.id, { policy, notes }));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="section">
      <div className="card-head"><h2>Revisión de sus productos</h2>{data.updated_by && <span className="muted small">Último cambio: {data.updated_by}</span>}</div>
      <div className="choice">
        {(Object.keys(data.policies) as SupplierPolicy[]).map((k) => (
          <label key={k} className={policy === k ? "on" : ""} aria-disabled={!editable}>
            <input type="radio" name="policy" value={k} checked={policy === k} disabled={!editable} onChange={() => setPolicy(k)} />
            <Icon name={k === "revisar_todo" ? "shield" : k === "auto" ? "chart" : "check"} size={18} />
            <span><b>{data.policies[k]}</b><small>{help[k]}</small></span>
          </label>
        ))}
      </div>
      <div className="field" style={{ marginTop: 12 }}>
        <label htmlFor="sup-notes">Notas internas</label>
        <textarea id="sup-notes" rows={2} value={notes} disabled={!editable} placeholder="p. ej. acordamos que envíe fichas con voltaje"
          onChange={(e) => setNotes(e.target.value)} />
      </div>
      {editable && dirty && (
        <div className="row" style={{ gap: 6, justifyContent: "flex-end", marginTop: 10 }}>
          <button type="button" className="btn btn-sm" onClick={() => { setPolicy(data.policy); setNotes(data.notes); }}>Descartar</button>
          <button type="button" className="btn btn-sm btn-primary" onClick={save} disabled={busy}>{busy ? "Guardando…" : "Guardar"}</button>
        </div>
      )}
      {!editable && <div className="hint" style={{ marginTop: 10 }}><Icon name="lock" size={16} /> Solo un administrador puede cambiar la política.</div>}
      {err && <div className="error" role="alert">{err}</div>}
    </section>
  );
}

function Equivalences({ data, taxonomy, isAdmin, onChanged }: {
  data: SupplierDetail; taxonomy: CategoryTemplate[]; isAdmin: boolean; onChanged: () => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [cat, setCat] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      await onChanged();
      return true;
    } catch (e) {
      setErr((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="section">
      <div className="card-head">
        <h2>Equivalencias de categoría</h2>
        <span className="muted">Cómo nombra este proveedor sus categorías, en la taxonomía de Altara</span>
      </div>
      <p className="muted small" style={{ marginTop: 0 }}>
        Una equivalencia confirmada evita marcar el producto como reclasificado y, si las fuentes no permiten
        clasificarlo, se usa como respaldo de la categoría.
      </p>
      <div className="table-wrap flat">
        <table className="grid">
          <thead><tr><th>El proveedor dice</th><th>En Altara es</th><th>Confirmada por</th><th /></tr></thead>
          <tbody>
            {data.category_maps.map((m) => (
              <tr key={m.id}>
                <td><b>«{m.supplier_category}»</b></td>
                <td>{m.category}</td>
                <td>{m.created_by}<div className="muted small">{m.source === "revisor" ? "Desde la revisión de un producto" : "Administración"} · {formatDateTime(m.created_at)}</div></td>
                <td className="right">
                  {isAdmin && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => run(() => api.deleteCategoryMap(m.id))}><Icon name="x" size={14} />Quitar</button>}
                </td>
              </tr>
            ))}
            {data.unmapped.map((u) => (
              <tr key={`u-${u.supplier_category}`} className={u.general ? "" : "suggested"}>
                <td>
                  <b>«{u.supplier_category}»</b>
                  <div className="muted small">{u.general ? "La taxonomía ya la reconoce" : "Hoy sus productos se marcan como reclasificados"}</div>
                </td>
                <td>{u.category}</td>
                <td>{u.general ? <Chip tone="neutro" icon="tag">General</Chip> : <Chip tone="info" icon="help">Sugerida</Chip>}</td>
                <td className="right">
                  {!u.general && (
                    <button type="button" className="btn btn-sm" disabled={busy || !u.category_id}
                      onClick={() => run(() => api.saveCategoryMap(data.name, u.supplier_category, u.category_id))}>
                      <Icon name="check" size={14} />Confirmar
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {!data.category_maps.length && !data.unmapped.length && (
              <tr><td colSpan={4} className="empty">Sin equivalencias. Agrega una abajo.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <form className="add-map" onSubmit={async (e) => {
        e.preventDefault();
        if (await run(() => api.saveCategoryMap(data.name, name, cat))) { setName(""); setCat(""); }
      }}>
        <div className="field">
          <label htmlFor="map-name">El proveedor dice</label>
          <input id="map-name" value={name} placeholder="p. ej. Línea blanca" onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="map-cat">En Altara es</label>
          <select id="map-cat" value={cat} onChange={(e) => setCat(e.target.value)}>
            <option value="">Elige una categoría</option>
            {taxonomy.map((t) => <option key={t.category_id} value={t.category_id}>{t.path.replaceAll(">", "›")}</option>)}
          </select>
        </div>
        <button type="submit" className="btn btn-primary" disabled={busy || !name.trim() || !cat}><Icon name="plus" size={16} />Agregar</button>
      </form>
      {err && <div className="error" role="alert">{err}</div>}
    </section>
  );
}

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { SupplierLevel, SupplierSettings } from "../api/types";
import { useAuth } from "../components/auth";
import { useRuns } from "../components/runs";
import { Icon, LoadState, Modal, Pagination, SearchInput, Toggle, useDebounced, useLoad } from "../components/ui";
import { Select } from "./Bandeja";

export function LevelBadge({ level, size = "md" }: { level: SupplierLevel; size?: "md" | "lg" }) {
  return (
    <span className={`level level-${level ?? "none"} level-${size}`} title={level ? `Nivel ${level}` : "Sin productos suficientes para calificar"}>
      {level ?? "–"}
    </span>
  );
}

export function IndexBar({ value, settings }: { value: number | null; settings: SupplierSettings }) {
  if (value === null) return <span className="muted">—</span>;
  const tone = value >= settings.level_a ? "ok" : value >= settings.level_b ? "info" : "warn";
  return (
    <span className="row nowrap" style={{ gap: 8 }}>
      <b className="tnum">{value}</b>
      <span className={`ibar ibar-${tone}`}><span style={{ width: `${value}%` }} /></span>
    </span>
  );
}

const pct = (x: number) => `${Math.round(x * 100)}%`;

export default function Proveedores() {
  const { version } = useRuns();
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [level, setLevel] = useState("");
  const [sort, setSort] = useState("nivel");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(20);
  const [criteria, setCriteria] = useState(false);
  const [reload, setReload] = useState(0);
  useEffect(() => setPage(1), [dq, level, sort, size]);
  const { data, error, loading } = useLoad(
    () => api.suppliers({ p: page, size, q: dq, level, sort }), [page, size, dq, level, sort, version, reload]);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Proveedores</h1>
          <p className="muted">Calidad de la información que envía cada proveedor, medida con sus productos procesados.</p>
        </div>
        <button type="button" className="btn" onClick={() => setCriteria(true)}>
          <Icon name={isAdmin ? "edit" : "help"} size={16} />Criterios de nivel
        </button>
      </div>
      <LoadState loading={loading && !data} error={error} />
      {data && (
        <>
          <div className="level-summary">
            {(["A", "B", "C"] as const).map((l) => (
              <button type="button" key={l} className={`level-card${level === l ? " on" : ""}`} onClick={() => setLevel(level === l ? "" : l)}>
                <LevelBadge level={l} size="lg" />
                <div>
                  <b>{data.facets[l]}</b>
                  <span className="muted small">
                    {l === "A" ? `Índice ≥ ${data.settings.level_a}` : l === "B" ? `Índice ${data.settings.level_b}–${data.settings.level_a - 1}` : `Índice < ${data.settings.level_b}`}
                  </span>
                </div>
              </button>
            ))}
            <div className="level-card static">
              <LevelBadge level={null} size="lg" />
              <div><b>{data.facets.sin_nivel}</b><span className="muted small">Menos de {data.settings.min_products} productos</span></div>
            </div>
          </div>

          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
            <div className="filters">
              <Select label="Nivel" value={level} onChange={setLevel}
                options={[["", "Todos"], ["A", "Nivel A"], ["B", "Nivel B"], ["C", "Nivel C"], ["sin_nivel", "Sin calificar"]]} />
              <Select label="Ordenar por" value={sort} onChange={setSort}
                options={[["nivel", "Primero los que más fallan"], ["nombre", "Nombre"], ["productos", "Más productos"]]} />
            </div>
            <SearchInput value={q} onChange={setQ} placeholder="Buscar proveedor" />
          </div>

          <div className="table-wrap">
            <table className="grid">
              <thead>
                <tr><th>Proveedor</th><th>Nivel</th><th>Índice</th><th>Productos</th><th>Aprobados sin intervención</th><th>Problemas más frecuentes</th><th>Revisión</th></tr>
              </thead>
              <tbody>
                {data.items.map((s) => (
                  <tr key={s.id}>
                    <td>
                      <Link className="cell-title" to={`/proveedores/${s.id}`}>{s.name}</Link>
                      {!!s.category_maps && <div className="muted small">{s.category_maps} equivalencia{s.category_maps === 1 ? "" : "s"} de categoría</div>}
                    </td>
                    <td><LevelBadge level={s.level} /></td>
                    <td><IndexBar value={s.index} settings={data.settings} /></td>
                    <td className="tnum">{s.products || <span className="muted">Sin procesar</span>}</td>
                    <td className="tnum">{s.products ? pct(s.approval_rate) : "—"}</td>
                    <td>
                      {s.main_issues.length
                        ? <ul className="issue-list">{s.main_issues.map((i) => <li key={i.key}>{i.label} <span className="muted">· {i.count}</span></li>)}</ul>
                        : <span className="muted">{s.products ? "Sin problemas" : "—"}</span>}
                    </td>
                    <td>
                      {s.supervision
                        ? <span className="chip chip-warn" title={s.supervision}><Icon name="shield" size={14} />Todo a revisión</span>
                        : <span className="muted small">{s.policy_label}</span>}
                    </td>
                  </tr>
                ))}
                {!data.items.length && <tr><td colSpan={7} className="empty"><Icon name="filter" /> Ningún proveedor coincide.</td></tr>}
              </tbody>
            </table>
          </div>
          <Pagination page={data.page} pages={data.pages} total={data.total} pageSize={data.page_size} onPage={setPage} onPageSize={setSize} noun="proveedores" />
        </>
      )}
      {criteria && data && (
        <Criteria settings={data.settings} editable={isAdmin} onClose={() => setCriteria(false)}
          onSaved={() => { setCriteria(false); setReload((n) => n + 1); }} />
      )}
    </>
  );
}

function Criteria({ settings, editable, onClose, onSaved }: {
  settings: SupplierSettings; editable: boolean; onClose: () => void; onSaved: () => void;
}) {
  const [v, setV] = useState({ ...settings });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function save() {
    setBusy(true);
    setErr(null);
    try {
      await api.updateSupplierSettings(v);
      onSaved();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }
  const num = (k: "level_a" | "level_b" | "min_products", label: string, unit: string) => (
    <div className="field">
      <label htmlFor={`c-${k}`}>{label}</label>
      <div className="input-unit">
        <input id={`c-${k}`} type="number" value={v[k]} disabled={!editable} onChange={(e) => setV({ ...v, [k]: Number(e.target.value) })} />
        <span>{unit}</span>
      </div>
    </div>
  );
  return (
    <Modal title="Criterios de nivel" onClose={onClose} footer={editable ? (
      <>
        <button type="button" className="btn" onClick={onClose}>Cancelar</button>
        <button type="button" className="btn btn-primary" onClick={save} disabled={busy}>{busy ? "Guardando…" : "Guardar"}</button>
      </>
    ) : <button type="button" className="btn" onClick={onClose}>Cerrar</button>}>
      <p className="muted">
        El índice combina el porcentaje de productos aprobados sin intervención (60 %) y la confianza media de sus
        productos (40 %). Se calcula con el último procesamiento de cada paquete.
      </p>
      <div className="params" style={{ marginTop: 12 }}>
        {num("level_a", "Nivel A desde", "/100")}
        {num("level_b", "Nivel B desde", "/100")}
        {num("min_products", "Calificar desde", "productos")}
      </div>
      <div className="toggle-row">
        <div>
          <b>Revisar todo lo de proveedores nivel C</b>
          <div className="muted small">En el próximo procesamiento, todos sus productos van a la bandeja, aunque cumplan las reglas. Cada proveedor puede tener su propia política.</div>
        </div>
        <Toggle checked={v.review_level_c} disabled={!editable} label="Revisar todo lo de nivel C" onChange={(x) => setV({ ...v, review_level_c: x })} />
      </div>
      {!editable && <div className="hint"><Icon name="lock" size={16} /> Solo un administrador puede cambiar los criterios.</div>}
      {err && <div className="error" role="alert">{err}</div>}
    </Modal>
  );
}

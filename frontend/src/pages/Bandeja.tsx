import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { ProductRecord } from "../api/types";
import { useRuns } from "../components/runs";
import {
  Chip, Confidence, Icon, LoadState, Pagination, SearchInput, StatusChip, useAttributeSpecs, useDebounced, useLoad,
} from "../components/ui";

export function mainReason(r: ProductRecord, label: (n: string) => string = (n) => n): { tone: "warn" | "info" | "neutro"; text: string } {
  if (r.reasons.length) {
    const x = r.reasons[0];
    return { tone: x.code === "EVIDENCIA_INVALIDA" ? "info" : "warn", text: x.message };
  }
  const corrected = r.attributes.find((a) => a.status === "corregido_por_aclaracion");
  if (corrected) return { tone: "info", text: `${label(corrected.name)} corregida por el proveedor` };
  const converted = r.attributes.find((a) => a.status === "convertido");
  if (converted) return { tone: "info", text: `Convertido: ${converted.conversion ?? label(converted.name)}` };
  if (r.category_changed) return { tone: "info", text: `Reclasificado desde «${r.supplier_category}»` };
  return { tone: "neutro", text: "Sin novedades" };
}

export const REASONS: [string, string][] = [
  ["", "Todos"], ["CONFLICTO_NO_RESUELTO", "Conflicto entre fuentes"], ["FALTANTE_OBLIGATORIO", "Falta un dato"],
  ["VOLTAJE_INCOMPATIBLE", "Voltaje"], ["TITULO_ENGANOSO", "Título engañoso"], ["CATEGORIA_INCIERTA", "Categoría incierta"],
  ["PROVEEDOR_EN_OBSERVACION", "Proveedor en observación"], ["REGLA_PERSONALIZADA", "Regla de contenido"],
  ["UNIDAD_SIN_CONVERSION", "Unidad sin conversión"],
  ["corregido", "Corregido por el proveedor"], ["convertido", "Unidad convertida"], ["reclasificado", "Reclasificado"],
];

const leaf = (r: ProductRecord) => r.category_path.split(" › ").at(-1) ?? r.category_id;

export default function Bandeja() {
  const { version } = useRuns();
  const label = useAttributeSpecs();
  const [params, setParams] = useSearchParams();
  const get = (k: string, d = "") => params.get(k) ?? d;
  const [q, setQ] = useState(get("q"));
  const dq = useDebounced(q);
  const view = get("vista", "pendientes");
  const p = Number(get("p", "1"));
  const size = Number(get("n", "20"));

  function set(changes: Record<string, string | number>, resetPage = true) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) v === "" ? next.delete(k) : next.set(k, String(v));
    if (resetPage && !("p" in changes)) next.delete("p");
    setParams(next, { replace: true });
  }
  useEffect(() => {
    if (dq !== get("q")) set({ q: dq });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dq]);

  const query = {
    p, size, q: get("q"), category: get("categoria"), supplier: get("proveedor"), reason: get("motivo"),
    sort: get("orden", "prioridad"),
    status: view === "aprobados" ? "APROBADO" : view === "revision" ? "REVISION_HUMANA" : "",
    decision: view === "pendientes" ? "pendiente" : view === "decididos" ? "decidido" : "",
  };
  const { data, error, loading } = useLoad(() => api.records(query), [JSON.stringify(query), version]);
  const f = data?.facets;
  const total = f ? f.status.APROBADO + f.status.REVISION_HUMANA : 0;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Bandeja de revisión</h1>
          <p className="muted">Lo que necesita tu decisión aparece primero, del menos al más confiable.</p>
        </div>
      </div>
      <LoadState loading={loading && !data} error={error} />
      {data && f && (
        <>
          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
            <div className="segmented" role="group" aria-label="Vista">
              {([
                ["pendientes", `Pendientes · ${f.pending}`], ["revision", `En revisión · ${f.status.REVISION_HUMANA}`],
                ["aprobados", `Aprobados · ${f.status.APROBADO}`], ["decididos", `Decididos · ${f.decided}`], ["todos", `Todos · ${total}`],
              ] as const).map(([k, l]) => (
                <button key={k} type="button" aria-pressed={view === k} onClick={() => set({ vista: k })}>{l}</button>
              ))}
            </div>
            <SearchInput value={q} onChange={setQ} placeholder="Buscar por ID, SKU, título o marca" />
          </div>

          <div className="filters">
            <Select label="Categoría" value={get("categoria")} onChange={(v) => set({ categoria: v })}
              options={[["", "Todas"], ...f.categories.map(([id, path]) => [id, path.split(" › ").at(-1)!] as [string, string])]} />
            <Select label="Proveedor" value={get("proveedor")} onChange={(v) => set({ proveedor: v })}
              options={[["", "Todos"], ...f.suppliers.map((s) => [s, s] as [string, string])]} />
            <Select label="Motivo" value={get("motivo")} onChange={(v) => set({ motivo: v })} options={REASONS} />
            <Select label="Ordenar por" value={get("orden", "prioridad")} onChange={(v) => set({ orden: v })}
              options={[["prioridad", "Prioridad de revisión"], ["confianza", "Menor confianza"], ["-confianza", "Mayor confianza"], ["producto", "ID de producto"]]} />
          </div>

          <div className="table-wrap">
            <table className="grid">
              <thead>
                <tr><th>Producto</th><th>Categoría</th><th>Estado</th><th style={{ width: "34%" }}>Motivo principal</th><th>Confianza</th></tr>
              </thead>
              <tbody>
                {data.items.map((r) => {
                  const m = mainReason(r, label);
                  return (
                    <tr key={r.product_id}>
                      <td>
                        <div className="cell-id">{r.product_id} · {r.supplier}</div>
                        <Link className="cell-title" to={`/productos/${r.product_id}`}>{r.suggested_title}</Link>
                      </td>
                      <td>
                        {leaf(r)}
                        {r.category_changed && <div style={{ marginTop: 6 }}><Chip tone="info" icon="swap">Reclasificado</Chip></div>}
                      </td>
                      <td>
                        <StatusChip status={r.status} />
                        {r.human_decision && <div className="muted small" style={{ marginTop: 4 }}>{DECISION[r.human_decision.decision]} por {r.human_decision.user}</div>}
                      </td>
                      <td><div className={`reason reason-${m.tone}`}><Icon name={m.tone === "warn" ? "alert" : m.tone === "info" ? "swap" : "dot"} size={16} /><span>{m.text}</span></div></td>
                      <td><Confidence value={r.confidence} /></td>
                    </tr>
                  );
                })}
                {!data.items.length && (
                  <tr><td colSpan={5} className="empty">
                    {view === "pendientes" ? <><Icon name="check" /> No hay productos esperando tu decisión.</> : <><Icon name="filter" /> Ningún producto coincide con los filtros.</>}
                  </td></tr>
                )}
              </tbody>
            </table>
          </div>
          <Pagination page={data.page} pages={data.pages} total={data.total} pageSize={data.page_size}
            onPage={(n) => set({ p: n }, false)} onPageSize={(n) => set({ n })} />
        </>
      )}
    </>
  );
}

export const DECISION: Record<string, string> = { aprobar: "Aprobado", rechazar: "Rechazado", editar: "Editado" };

export function Select({ label, value, onChange, options }: {
  label: string; value: string; onChange: (v: string) => void; options: [string, string][];
}) {
  const id = `f-${label}`;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </div>
  );
}

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useRuns } from "../components/runs";
import { Chip, Icon, LoadState, Pagination, SearchInput, StatusChip, useDebounced, useLoad } from "../components/ui";
import { Select } from "./Bandeja";

export default function Productos() {
  const { version } = useRuns();
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [supplier, setSupplier] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(20);
  useEffect(() => setPage(1), [dq, supplier, status, size]);
  const { data, error, loading } = useLoad(
    () => api.products({ p: page, size, q: dq, supplier, status }), [page, size, dq, supplier, status, version]);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Productos</h1>
          <p className="muted">Altas recibidas en el paquete activo, con sus fuentes de información.</p>
        </div>
      </div>
      <LoadState loading={loading && !data} error={error} />
      {data && (
        <>
          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
            <div className="filters">
              <Select label="Proveedor" value={supplier} onChange={setSupplier}
                options={[["", "Todos"], ...data.suppliers.map((s) => [s, s] as [string, string])]} />
              <Select label="Estado" value={status} onChange={setStatus}
                options={[["", "Todos"], ["APROBADO", "Aprobado"], ["REVISION_HUMANA", "Revisión humana"], ["SIN_PROCESAR", "Sin procesar"]]} />
            </div>
            <SearchInput value={q} onChange={setQ} placeholder="Buscar por ID, SKU, marca o modelo" />
          </div>
          <div className="table-wrap">
            <table className="grid">
              <thead>
                <tr><th>Producto</th><th>SKU</th><th>Categoría del proveedor</th><th>Fuentes</th><th>Estado</th><th>Proveedor</th></tr>
              </thead>
              <tbody>
                {data.items.map((p) => (
                  <tr key={p.product_id}>
                    <td>
                      <div className="cell-id">{p.product_id}</div>
                      <Link className="cell-title" to={`/catalogo/productos/${p.product_id}`}>{p.brand} {p.model}</Link>
                      <div className="muted small">{p.supplier_title}</div>
                    </td>
                    <td className="mono">{p.sku}</td>
                    <td>{p.supplier_category}</td>
                    <td>
                      <div className="row" style={{ gap: 6 }}>
                        <Chip tone="neutro" icon="sheet">Alta</Chip>
                        {p.has_datasheet && <Chip tone="neutro" icon="doc">Ficha</Chip>}
                        {p.has_clarification && <Chip tone="info" icon="mail">Aclaración</Chip>}
                      </div>
                    </td>
                    <td>{p.status ? <Link to={`/productos/${p.product_id}`}><StatusChip status={p.status} /></Link> : <span className="muted nowrap">Sin procesar</span>}</td>
                    <td>{p.supplier}</td>
                  </tr>
                ))}
                {!data.items.length && <tr><td colSpan={6} className="empty"><Icon name="filter" /> Ningún producto coincide con la búsqueda.</td></tr>}
              </tbody>
            </table>
          </div>
          <Pagination page={data.page} pages={data.pages} total={data.total} pageSize={data.page_size} onPage={setPage} onPageSize={setSize} />
        </>
      )}
    </>
  );
}

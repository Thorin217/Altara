import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { ProductRecord } from "../api/types";
import { useRuns } from "../components/runs";
import { Confidence, Empty, Icon, LoadState, Pagination, StatusChip, formatDateTime, useLoad } from "../components/ui";
import { ModeLabel } from "./Cargas";

type Tab = "REVISION_HUMANA" | "APROBADO" | "";

const REASON_NAME: Record<string, string> = {
  CONFLICTO_NO_RESUELTO: "conflictos", FALTANTE_OBLIGATORIO: "faltantes", VOLTAJE_INCOMPATIBLE: "voltaje",
  TITULO_ENGANOSO: "título engañoso", CATEGORIA_INCIERTA: "categoría", CONTENIDO_NO_VERIFICADO: "contenido",
};

async function exportCsv(status: Tab) {
  const rows: ProductRecord[] = [];
  for (let p = 1; ; p++) {
    const page = await api.records({ p, size: 100, status, sort: "producto" });
    rows.push(...page.items);
    if (p >= page.pages) break;
  }
  const head = ["product_id", "titulo_sugerido", "categoria", "estado", "confianza", "proveedor", "motivos", "decision"];
  const esc = (v: unknown) => `"${String(v ?? "").replaceAll('"', '""')}"`;
  const lines = rows.map((r) =>
    [r.product_id, r.suggested_title, r.category_path, r.status, r.confidence, r.supplier,
      r.reasons.map((x) => `${x.rule} ${x.message}`).join(" | "), r.human_decision?.decision ?? ""].map(esc).join(","));
  const blob = new Blob(["﻿" + [head.join(","), ...lines].join("\n")], { type: "text/csv;charset=utf-8" });
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: "altara_productos.csv" });
  a.click();
  URL.revokeObjectURL(a.href);
}

export default function Panel() {
  const { version, openUpload } = useRuns();
  const [tab, setTab] = useState<Tab>("REVISION_HUMANA");
  const [page, setPage] = useState(1);
  const metrics = useLoad(api.metrics, [version]);
  const list = useLoad(() => api.records({ p: page, size: 10, status: tab }), [page, tab, version]);
  const s = metrics.data?.summary;
  const facets = list.data?.facets;

  if (metrics.data && !metrics.data.run) {
    return (
      <Empty title="Aún no hay productos procesados">
        <p>Carga el paquete de un proveedor para que Altara revise, normalice y complete cada ficha.</p>
        <button type="button" className="btn btn-brand" onClick={openUpload}><Icon name="upload" size={18} />Cargar paquete</button>
      </Empty>
    );
  }

  const total = s?.products ?? 0;
  const pct = total ? Math.round(((s?.approved ?? 0) / total) * 100) : 0;
  const pendingKinds = Object.entries(s?.by_reason ?? {}).filter(([k]) => REASON_NAME[k]).map(([k, n]) => `${n} ${REASON_NAME[k]}`);
  const cats = Object.values(s?.by_category ?? {}).map((c) => ({
    name: c.category.split(" › ").at(-1)!, ok: c.APROBADO, total: c.APROBADO + c.REVISION_HUMANA,
  })).sort((a, b) => b.total - a.total || a.name.localeCompare(b.name));
  const maxCat = Math.max(1, ...cats.map((c) => c.total));

  function changeTab(t: Tab) {
    setTab(t);
    setPage(1);
  }

  return (
    <>
      <LoadState loading={metrics.loading && !metrics.data} error={metrics.error} />
      {s && metrics.data?.run && (
        <>
          <div className="page-head">
            <div>
              <h1>Panel</h1>
              <p className="muted">
                {metrics.data.package?.name ?? "Paquete"} · procesado {formatDateTime(metrics.data.run.finished_at)} por {metrics.data.run.started_by}
              </p>
            </div>
            <ModeLabel run={metrics.data.run} />
          </div>
          <div className="stat-cards">
            <Stat label="Productos procesados" pill={<span className="pill"><Icon name="folder" size={14} />{metrics.data.package?.suppliers.length ?? 0} proveedores</span>}
              value={total} foot={`${s.reclassified ?? 0} reclasificados · ${s.corrections ?? 0} corregidos por el proveedor`} sub={`${s.conversions ?? 0} conversiones de unidades con fórmula`} />
            <Stat label="Aprobación automática" pill={<span className="pill pill-ok"><Icon name="check" size={14} />{s.approved} de {total}</span>}
              value={`${pct}%`} foot="Sin intervención humana" sub="Cada dato con su cita en la fuente" />
            <Stat label="Esperan tu decisión" pill={<span className="pill pill-warn"><Icon name="alert" size={14} />En revisión</span>}
              value={facets?.pending ?? s.review ?? 0} foot={pendingKinds.join(" · ") || "Nada pendiente"} sub="Cada uno con su motivo y su fuente" />
            <Stat label="Decididos por una persona" pill={<span className="pill"><Icon name="shield" size={14} />Trazado</span>}
              value={facets?.decided ?? 0} foot="Con revisor y fecha" sub="Quedan en el historial del producto" />
          </div>

          <section className="section">
            <div className="card-head" style={{ alignItems: "flex-start" }}>
              <div>
                <h2>Resultado por categoría</h2>
                <p className="muted" style={{ margin: "4px 0 0" }}>Productos procesados y aprobados automáticamente</p>
              </div>
              <div className="legend">
                <span><i style={{ background: "var(--bermuda)" }} />Aprobados</span>
                <span><i style={{ background: "var(--endeavour)" }} />A revisión</span>
              </div>
            </div>
            <div className="bars">
              {cats.map((c) => (
                <div className="bar-row" key={c.name}>
                  <span>{c.name}</span>
                  <span className="bar-track" style={{ width: `${(c.total / maxCat) * 100}%` }}>
                    <span className="bar-a" style={{ width: `${(c.ok / c.total) * 100}%` }} />
                    <span className="bar-b" style={{ width: `${((c.total - c.ok) / c.total) * 100}%` }} />
                  </span>
                  <span className="muted">{c.ok} de {c.total}</span>
                </div>
              ))}
            </div>
          </section>

          <div className="row" style={{ justifyContent: "space-between" }}>
            <div className="segmented" role="group" aria-label="Filtrar productos">
              <button type="button" aria-pressed={tab === "REVISION_HUMANA"} onClick={() => changeTab("REVISION_HUMANA")}>Por revisar · {s.review}</button>
              <button type="button" aria-pressed={tab === "APROBADO"} onClick={() => changeTab("APROBADO")}>Aprobados · {s.approved}</button>
              <button type="button" aria-pressed={tab === ""} onClick={() => changeTab("")}>Todos · {total}</button>
            </div>
            <button type="button" className="btn" onClick={() => exportCsv(tab)}><Icon name="download" size={18} />Exportar</button>
          </div>
          {list.data && (
            <>
              <div className="table-wrap">
                <table className="grid">
                  <thead><tr><th>Producto</th><th>Categoría</th><th>Estado</th><th>Confianza</th><th>Proveedor</th></tr></thead>
                  <tbody>
                    {list.data.items.map((r) => (
                      <tr key={r.product_id}>
                        <td>
                          <div className="cell-id">{r.product_id}</div>
                          <Link className="cell-title" to={`/productos/${r.product_id}`}>{r.suggested_title}</Link>
                        </td>
                        <td>{r.category_path.split(" › ").at(-1)}</td>
                        <td><StatusChip status={r.status} /></td>
                        <td><Confidence value={r.confidence} /></td>
                        <td>{r.supplier}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} pageSize={list.data.page_size} onPage={setPage} />
            </>
          )}
        </>
      )}
    </>
  );
}

function Stat({ label, pill, value, foot, sub }: { label: string; pill: ReactNode; value: number | string; foot: string; sub: string }) {
  return (
    <div className="stat">
      <div className="stat-top"><span>{label}</span>{pill}</div>
      <div className="stat-value">{value}</div>
      <div className="stat-foot">{foot}</div>
      <div className="stat-sub">{sub}</div>
    </div>
  );
}

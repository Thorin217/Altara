import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { Fragment } from "../api/types";
import { Icon, LoadState, formatDate, useLoad } from "../components/ui";

const GROUPS: { key: string; title: string; icon: string; match: (f: Fragment) => boolean }[] = [
  { key: "excel", title: "Alta del proveedor", icon: "sheet", match: (f) => f.source_type.startsWith("excel") },
  { key: "pdf", title: "Ficha técnica", icon: "doc", match: (f) => f.source_type === "ficha_pdf" },
  { key: "mail", title: "Aclaración del proveedor", icon: "mail", match: (f) => f.source_type === "correo" },
];

export default function ProductoFuentes() {
  const { id = "" } = useParams();
  const { data, error, loading } = useLoad(() => api.product(id), [id]);

  return (
    <>
      <nav className="breadcrumb" aria-label="Ruta">
        <Link to="/catalogo/productos">Productos</Link><span>/</span><span>{id}</span>
      </nav>
      <LoadState loading={loading} error={error} />
      {data && (
        <>
          <header className="stack">
            <span className="cell-id">{data.base.product_id} · SKU {data.base.sku}</span>
            <h1>{data.base.brand} {data.base.model}</h1>
            <div className="muted">{data.base.supplier}</div>
            {data.processed && (
              <div><Link className="btn btn-primary" to={`/productos/${id}`}>Ver resultado de la revisión</Link></div>
            )}
          </header>
          {GROUPS.map((g) => {
            const items = data.fragments.filter(g.match);
            if (!items.length) return null;
            const doc = items[0].doc_id.split("!")[0];
            const date = items.find((f) => f.doc_date)?.doc_date;
            return (
              <section className="card source-group" key={g.key}>
                <div className="card-head">
                  <h2 className="row" style={{ gap: 10 }}><Icon name={g.icon} />{g.title}</h2>
                  <span className="muted">{g.key === "excel" ? "Datos_Alta_Productos_Arcadia.xlsx" : doc}{date ? ` · ${formatDate(date)}` : ""}</span>
                </div>
                {g.key === "mail" ? (
                  <div className="stack">
                    {items.filter((f) => f.location === "asunto").map((f) => (
                      <div key={f.fragment_id}><span className="muted">Asunto: </span><b>{f.text}</b></div>
                    ))}
                    <blockquote className="quote" style={{ margin: 0 }}>
                      {items.filter((f) => f.location !== "asunto").map((f) => <div key={f.fragment_id}>{f.text}</div>)}
                    </blockquote>
                  </div>
                ) : (
                  <dl className="kv">
                    {items.map((f) => (
                      <div key={f.fragment_id} style={{ display: "contents" }}>
                        <dt>{f.label ?? f.location}</dt>
                        <dd>{f.label ? f.text.slice(f.label.length).trim() : f.text}</dd>
                      </div>
                    ))}
                  </dl>
                )}
              </section>
            );
          })}
        </>
      )}
    </>
  );
}

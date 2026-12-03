import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../components/auth";
import { CategoryEditor } from "../components/TaxonomyEditors";
import { Chip, Icon, LoadState, Toggle, formatDateTime, useLoad } from "../components/ui";

export default function Plantilla() {
  const { id = "" } = useParams();
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const manage = useLoad(api.taxonomyManage, [id]);
  const schema = useLoad(() => api.template(id).catch(() => null), [id]);
  const [editing, setEditing] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [changed, setChanged] = useState(false);
  const cat = manage.data?.categories.find((c) => c.category_id === id);
  const attr = (n: string) => manage.data?.attributes.find((a) => a.name === n);

  async function reload() {
    manage.setData(await api.taxonomyManage());
    schema.setData(await api.template(id).catch(() => null));
    setChanged(true);
  }
  async function toggle(active: boolean) {
    setErr(null);
    try {
      await api.toggleCategory(id, active);
      await reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  return (
    <>
      <nav className="breadcrumb" aria-label="Ruta">
        <Link to="/catalogo/taxonomia">Taxonomía</Link><span>/</span><span>{cat?.leaf ?? id}</span>
      </nav>
      <LoadState loading={manage.loading && !manage.data} error={manage.error} />
      {manage.data && !cat && <div className="error">La categoría {id} no existe.</div>}
      {cat && (
        <>
          <div className="page-head">
            <div className="stack" style={{ gap: 4 }}>
              <span className="cat-path">{cat.levels.slice(0, -1).join(" › ")}</span>
              <h1>{cat.leaf} {!cat.active && <Chip tone="neutro">Inactiva</Chip>}</h1>
              <p className="muted" style={{ margin: 0 }}>
                Plantilla de extracción: los únicos atributos que se buscan en las fuentes para esta categoría.
                Cada valor debe venir con la cita del documento de donde salió.
              </p>
            </div>
            {isAdmin && (
              <div className="row" style={{ gap: 12 }}>
                <span className="row muted small" style={{ gap: 8 }}>
                  {cat.active ? "Activa" : "Inactiva"}
                  <Toggle checked={cat.active} label={cat.active ? "Desactivar categoría" : "Activar categoría"} onChange={toggle} />
                </span>
                <button type="button" className="btn btn-primary" onClick={() => setEditing(true)}><Icon name="edit" size={16} />Editar</button>
              </div>
            )}
          </div>
          {changed && (
            <div className="banner banner-info" role="status">
              <Icon name="refresh" size={18} />
              <span><b>Los cambios se aplican en el próximo procesamiento.</b></span>
              <Link className="btn btn-sm btn-primary" to="/cargas"><Icon name="play" size={14} />Ir a Cargas</Link>
            </div>
          )}
          {!cat.active && <div className="hint">Una categoría inactiva no se ofrece al clasificar. Los productos ya publicados no cambian.</div>}
          {err && <div className="error" role="alert">{err}</div>}

          <div className="table-wrap">
            <table className="grid">
              <thead><tr><th>Atributo</th><th>Tipo</th><th>Unidad</th><th>Cómo aparece en las fichas</th><th>Requisito</th></tr></thead>
              <tbody>
                {[...cat.required, ...cat.optional].map((n) => {
                  const a = attr(n);
                  return (
                    <tr key={n}>
                      <td><b>{a?.label ?? n}</b><div className="muted small mono">{n}</div></td>
                      <td>{a?.type}</td>
                      <td>{a?.unit || "—"}</td>
                      <td className="small">{a?.aliases.length ? a.aliases.join(", ") : <span className="muted">—</span>}</td>
                      <td>{cat.required.includes(n) ? <Chip tone="info" icon="shield">Obligatorio</Chip> : <Chip tone="neutro">Opcional</Chip>}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="two-col">
            <section className="section">
              <div className="card-head"><h2>Cómo se reconoce</h2></div>
              <dl className="kv">
                <dt>Palabras que la identifican</dt><dd>{cat.strong.join(", ") || "—"}</dd>
                <dt>Palabras que solo la sugieren</dt><dd>{cat.weak.join(", ") || "—"}</dd>
                <dt>Nombres de proveedores</dt><dd>{cat.supplier_aliases.join(", ") || "—"}</dd>
              </dl>
            </section>
            <section className="section">
              <div className="card-head"><h2>Título sugerido</h2></div>
              <p style={{ margin: 0 }}><b>{cat.title_type} Marca Modelo{cat.title_differentiator.map((n) => ` [${attr(n)?.label ?? n}]`).join("")}</b></p>
              <p className="muted small">Solo con valores validados en las fuentes; si un diferenciador no está respaldado, se omite.</p>
              {cat.updated_at && <p className="muted small">Última edición: {cat.updated_by} · {formatDateTime(cat.updated_at)}</p>}
            </section>
          </div>

          {schema.data?.response_schema && (
            <details className="card">
              <summary style={{ cursor: "pointer", fontWeight: 600 }}>Formato de extracción (JSON)</summary>
              <pre className="code" style={{ marginTop: 16 }}>{JSON.stringify(schema.data.response_schema, null, 2)}</pre>
            </details>
          )}
          {editing && manage.data && (
            <CategoryEditor cat={cat} attributes={manage.data.attributes} onClose={() => setEditing(false)}
              onSaved={async () => { setEditing(false); await reload(); }} />
          )}
        </>
      )}
    </>
  );
}

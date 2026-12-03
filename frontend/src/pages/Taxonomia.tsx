import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { TaxAttribute, TaxCategory } from "../api/types";
import { useAuth } from "../components/auth";
import { AttributeEditor, CategoryEditor } from "../components/TaxonomyEditors";
import { UnitsPanel } from "../components/UnitsPanel";
import { Icon, LoadState, Pagination, SearchInput, useLoad } from "../components/ui";

export default function Taxonomia() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [params, setParams] = useSearchParams();
  const vista = params.get("vista");
  const tab = vista === "atributos" || vista === "unidades" ? vista : "categorias";
  const { data, error, loading, setData } = useLoad(api.taxonomyManage);
  const units = useLoad(api.units);
  const [newConv, setNewConv] = useState(false);
  const pendingUnits = (units.data?.proposals.length ?? 0) + (units.data?.units.reduce((n, u) => n + u.pending.length, 0) ?? 0);
  const [editingCat, setEditingCat] = useState<TaxCategory | "new" | null>(null);
  const [editingAttr, setEditingAttr] = useState<TaxAttribute | "new" | null>(null);
  const [q, setQ] = useState("");
  const [changed, setChanged] = useState(false);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(20);

  async function reload() {
    setData(await api.taxonomyManage());
    setChanged(true);
  }

  const cats = data?.categories ?? [];
  const allAttrs = (data?.attributes ?? []).filter((a) => !q || `${a.label} ${a.name} ${a.aliases.join(" ")}`.toLowerCase().includes(q.toLowerCase()));
  const pages = Math.max(1, Math.ceil(allAttrs.length / size));
  const current = Math.min(page, pages);
  const attrs = allAttrs.slice((current - 1) * size, current * size);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Taxonomía</h1>
          <p className="muted">Categorías en las que se puede publicar, los atributos que exige cada una y cómo se reconocen en las fuentes.</p>
        </div>
        {isAdmin && data && (tab === "categorias"
          ? <button type="button" className="btn btn-primary" onClick={() => setEditingCat("new")}><Icon name="plus" size={16} />Nueva categoría</button>
          : tab === "atributos"
            ? <button type="button" className="btn btn-primary" onClick={() => setEditingAttr("new")}><Icon name="plus" size={16} />Nuevo atributo</button>
            : <button type="button" className="btn btn-primary" onClick={() => setNewConv(true)}><Icon name="plus" size={16} />Nueva conversión</button>)}
      </div>
      {changed && (
        <div className="banner banner-info" role="status">
          <Icon name="refresh" size={18} />
          <span><b>Los cambios se aplican en el próximo procesamiento.</b> Los productos ya procesados conservan su resultado.</span>
          <Link className="btn btn-sm btn-primary" to="/cargas"><Icon name="play" size={14} />Ir a Cargas</Link>
        </div>
      )}
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", marginBottom: 16 }}>
        <div className="segmented" role="group" aria-label="Vista">
          <button type="button" aria-pressed={tab === "categorias"} onClick={() => setParams({})}>
            Categorías{data && ` · ${cats.filter((c) => c.active).length}`}
          </button>
          <button type="button" aria-pressed={tab === "atributos"} onClick={() => setParams({ vista: "atributos" })}>
            Atributos{data && ` · ${data.attributes.length}`}
          </button>
          <button type="button" aria-pressed={tab === "unidades"} onClick={() => setParams({ vista: "unidades" })}>
            Unidades{pendingUnits > 0 && <span className="count-dot">{pendingUnits}</span>}
          </button>
        </div>
        {tab === "atributos" && <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1); }} placeholder="Buscar atributo o etiqueta" />}
      </div>
      <LoadState loading={loading} error={error} />

      {data && tab === "categorias" && (
        <div className="cards">
          {cats.map((c) => (
            <Link key={c.category_id} className={`cat-card${c.active ? "" : " off"}`} to={`/catalogo/taxonomia/${c.category_id}`}>
              <span className="cat-path">{c.levels.slice(0, -1).join(" › ")}</span>
              <h2>{c.leaf}</h2>
              <span className="mono muted">{c.category_id}{!c.active && " · inactiva"}{!!c.products && ` · ${c.products} producto${c.products === 1 ? "" : "s"}`}</span>
              <div className="tags">
                {c.required.map((n) => <span key={n} className="tag tag-req">{c.attribute_labels[n] ?? n}</span>)}
              </div>
              <span className="muted" style={{ fontSize: 13 }}>{c.required.length} obligatorios · {c.optional.length} opcionales</span>
            </Link>
          ))}
        </div>
      )}

      {data && tab === "atributos" && (
        <div className="table-wrap">
          <table className="grid">
            <thead><tr><th>Atributo</th><th>Tipo</th><th>Cómo aparece en las fichas</th><th>Palabras en el texto</th><th>Lo usan</th>{isAdmin && <th />}</tr></thead>
            <tbody>
              {attrs.map((a) => (
                <tr key={a.name}>
                  <td><b>{a.label}</b><div className="muted small mono">{a.name}</div></td>
                  <td className="nowrap">{a.type}{a.unit && <span className="muted"> · {a.unit}</span>}</td>
                  <td>{a.aliases.length ? a.aliases.join(", ") : <span className="muted">—</span>}</td>
                  <td>{a.keywords.length ? a.keywords.join(", ") : <span className="muted">—</span>}</td>
                  <td className="small">{a.used_in.length ? a.used_in.join(", ") : <span className="muted">Ninguna categoría</span>}</td>
                  {isAdmin && <td className="right"><button type="button" className="btn btn-sm" onClick={() => setEditingAttr(a)}><Icon name="edit" size={14} />Editar</button></td>}
                </tr>
              ))}
              {!attrs.length && <tr><td colSpan={6} className="empty"><Icon name="filter" /> Ningún atributo coincide.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
      {data && tab === "atributos" && (
        <Pagination page={current} pages={pages} total={allAttrs.length} pageSize={size} onPage={setPage}
          onPageSize={(n) => { setSize(n); setPage(1); }} noun="atributos" />
      )}

      {tab === "unidades" && <LoadState loading={units.loading && !units.data} error={units.error} />}
      {tab === "unidades" && units.data && (
        <UnitsPanel data={units.data} isAdmin={isAdmin} creating={newConv} onCloseCreate={() => setNewConv(false)}
          onChange={async () => { units.setData(await api.units()); setChanged(true); }} />
      )}

      {editingCat && data && (
        <CategoryEditor cat={editingCat === "new" ? undefined : editingCat} attributes={data.attributes}
          onClose={() => setEditingCat(null)} onSaved={async () => { setEditingCat(null); await reload(); }} />
      )}
      {editingAttr && data && (
        <AttributeEditor attr={editingAttr === "new" ? undefined : editingAttr} types={data.types}
          onClose={() => setEditingAttr(null)} onSaved={async () => { setEditingAttr(null); await reload(); }} />
      )}
    </>
  );
}

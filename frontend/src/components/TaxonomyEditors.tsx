import { useState, type KeyboardEvent } from "react";
import { api } from "../api/client";
import type { AttrType, AttributeIn, CategoryIn, TaxAttribute, TaxCategory } from "../api/types";
import { Icon, Modal } from "./ui";

/** Lista de palabras: cada una queda como etiqueta. Se agrega con Enter, coma o el botón «Agregar». */
export function WordsInput({ id, value, onChange, placeholder }: {
  id: string; value: string[]; onChange: (v: string[]) => void; placeholder?: string;
}) {
  const [draft, setDraft] = useState("");
  function commit() {
    const parts = draft.split(",").map((x) => x.trim()).filter(Boolean);
    const lower = value.map((v) => v.toLowerCase());
    if (parts.length) onChange([...value, ...parts.filter((p) => !lower.includes(p.toLowerCase()))]);
    setDraft("");
  }
  function onKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      commit();
    } else if (e.key === "Backspace" && !draft && value.length) {
      onChange(value.slice(0, -1));
    }
  }
  return (
    <div className="words-wrap">
      <div className="words" onClick={() => document.getElementById(id)?.focus()}>
        {value.map((w) => (
          <span key={w} className="word">{w}
            <button type="button" aria-label={`Quitar ${w}`} onClick={() => onChange(value.filter((x) => x !== w))}><Icon name="x" size={12} /></button>
          </span>
        ))}
        <input id={id} value={draft} placeholder={value.length ? "Agregar otra…" : placeholder} onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKey} onBlur={commit} aria-describedby={`${id}-how`} />
        {draft.trim() && (
          <button type="button" className="word-add" onMouseDown={(e) => e.preventDefault()} onClick={commit}>
            <Icon name="plus" size={12} />Agregar «{draft.trim()}»
          </button>
        )}
      </div>
      <span id={`${id}-how`} className="words-how">
        <kbd>Enter</kbd> o <kbd>,</kbd> para agregar cada una · puedes pegar varias separadas por comas
        {value.length > 0 && <> · {value.length} agregada{value.length === 1 ? "" : "s"}</>}
      </span>
    </div>
  );
}

const TYPE_HELP: Record<AttrType, string> = {
  "número": "Cantidad con unidad (700 W, 1.7 L). Se compara entre fuentes y se convierte si hace falta.",
  "entero": "Conteo sin unidad (4 velocidades, 3 puertos).",
  "sí/no": "Presente o no (Bluetooth, plegable).",
  "texto": "Valor descriptivo (color, material, 220-240 V).",
};

export function AttributeEditor({ attr, types, onClose, onSaved }: {
  attr?: TaxAttribute; types: AttrType[]; onClose: () => void; onSaved: (a: TaxAttribute) => void;
}) {
  const [v, setV] = useState<AttributeIn>(attr
    ? { label: attr.label, type: attr.type, unit: attr.unit, aliases: attr.aliases, keywords: attr.keywords }
    : { label: "", type: "número", unit: "", aliases: [], keywords: [] });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function save() {
    setBusy(true);
    setErr(null);
    try {
      onSaved(attr ? await api.updateAttribute(attr.name, v) : await api.createAttribute(v));
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <Modal title={attr ? `Atributo · ${attr.label}` : "Nuevo atributo"} onClose={onClose} wide footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Cancelar</button>
        <button type="button" className="btn btn-primary" onClick={save} disabled={busy}>{busy ? "Guardando…" : attr ? "Guardar" : "Crear atributo"}</button>
      </>
    }>
      <div className="builder">
        <div className="builder-row">
          <div className="field grow">
            <label htmlFor="at-label">Nombre visible</label>
            <input id="at-label" value={v.label} placeholder="p. ej. Peso máximo del usuario" onChange={(e) => setV({ ...v, label: e.target.value })} />
            {attr && <span className="muted small mono">Clave interna: {attr.name}</span>}
          </div>
          <div className="field">
            <label htmlFor="at-type">Tipo</label>
            <select id="at-type" value={v.type} onChange={(e) => setV({ ...v, type: e.target.value as AttrType })}>
              {types.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
          {(v.type === "número" || v.type === "texto") && (
            <div className="field">
              <label htmlFor="at-unit">Unidad{v.type === "texto" && " (opcional)"}</label>
              <input id="at-unit" value={v.unit} placeholder="W, L, kg…" onChange={(e) => setV({ ...v, unit: e.target.value })} />
            </div>
          )}
        </div>
        <p className="muted small" style={{ margin: 0 }}>{TYPE_HELP[v.type]}</p>
        <div className="field">
          <label htmlFor="at-aliases">Cómo aparece en las fichas técnicas</label>
          <WordsInput id="at-aliases" value={v.aliases} onChange={(aliases) => setV({ ...v, aliases })} placeholder="p. ej. Potencia nominal" />
          <span className="muted small">El nombre de la fila en la ficha, tal como lo escribe el proveedor. Sin IA, esa fila se lee como este atributo; con IA sirve de pista.</span>
        </div>
        <div className="field">
          <label htmlFor="at-kw">Palabras que lo identifican en el texto libre</label>
          <WordsInput id="at-kw" value={v.keywords} onChange={(keywords) => setV({ ...v, keywords })} placeholder="p. ej. capacidad" />
          <span className="muted small">Desempatan cuando una frase trae varias cantidades con la misma unidad.</span>
        </div>
        {attr && attr.used_in.length > 0 && <div className="hint">Lo usan: {attr.used_in.join(", ")}. Los cambios aplican en el próximo procesamiento.</div>}
        {err && <div className="error" role="alert">{err}</div>}
      </div>
    </Modal>
  );
}

export function CategoryEditor({ cat, attributes, onClose, onSaved }: {
  cat?: TaxCategory; attributes: TaxAttribute[]; onClose: () => void; onSaved: (c: TaxCategory) => void;
}) {
  const [v, setV] = useState<CategoryIn>(cat
    ? { levels: cat.levels, required: cat.required, optional: cat.optional, strong: cat.strong, weak: cat.weak,
        supplier_aliases: cat.supplier_aliases, title_type: cat.title_type, title_differentiator: cat.title_differentiator }
    : { levels: ["", "", ""], required: [], optional: [], strong: [], weak: [], supplier_aliases: [], title_type: "", title_differentiator: [] });
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const label = (n: string) => attributes.find((a) => a.name === n)?.label ?? n;
  const unit = (n: string) => attributes.find((a) => a.name === n)?.unit;

  function cycle(name: string) {   // fuera → obligatorio → opcional → fuera
    const req = v.required.includes(name), opt = v.optional.includes(name);
    const required = req ? v.required.filter((x) => x !== name) : opt ? v.required : [...v.required, name];
    const optional = req ? [...v.optional, name] : opt ? v.optional.filter((x) => x !== name) : v.optional;
    setV({ ...v, required, optional, title_differentiator: v.title_differentiator.filter((x) => required.includes(x) || optional.includes(x)) });
  }
  const levels = [...v.levels, "", "", ""].slice(0, 3);
  const [initial] = useState(() => new Set([...v.required, ...v.optional]));   // los elegidos al abrir, primero
  const rank = (n: string) => (v.required.includes(n) && initial.has(n) ? 0 : v.optional.includes(n) && initial.has(n) ? 1 : 2);
  const visible = attributes
    .filter((a) => !q || a.label.toLowerCase().includes(q.toLowerCase()) || a.name.includes(q.toLowerCase()))
    .sort((a, b) => rank(a.name) - rank(b.name));

  async function save() {
    setBusy(true);
    setErr(null);
    const body = { ...v, levels: levels.map((x) => x.trim()).filter(Boolean) };
    try {
      onSaved(cat ? await api.updateCategory(cat.category_id, body) : await api.createCategory(body));
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <Modal title={cat ? `${cat.leaf} · ${cat.category_id}` : "Nueva categoría"} onClose={onClose} wide footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Cancelar</button>
        <button type="button" className="btn btn-primary" onClick={save} disabled={busy}>{busy ? "Guardando…" : cat ? "Guardar" : "Crear categoría"}</button>
      </>
    }>
      <div className="builder">
        <div className="field">
          <span className="field-label">Ubicación en el catálogo</span>
          <div className="builder-row levels">
            {["Departamento", "Familia", "Categoría"].map((ph, i) => (
              <input key={ph} aria-label={ph} placeholder={ph} value={levels[i]}
                onChange={(e) => { const l = [...levels]; l[i] = e.target.value; setV({ ...v, levels: l }); }} />
            ))}
          </div>
        </div>

        <div className="field">
          <span className="field-label">Atributos <span className="muted">· toca para alternar: obligatorio → opcional → no aplica</span></span>
          <div className="row" style={{ gap: 8, marginBottom: 6 }}>
            <div className="search" style={{ flex: 1 }}><Icon name="search" size={16} /><input value={q} placeholder="Buscar atributo" onChange={(e) => setQ(e.target.value)} /></div>
            <span className="muted small nowrap">{v.required.length} obligatorios · {v.optional.length} opcionales</span>
          </div>
          <div className="tchips attr-chips">
            {visible.map((a) => {
              const state = v.required.includes(a.name) ? "req" : v.optional.includes(a.name) ? "opt" : "";
              return (
                <button type="button" key={a.name} className={`tchip ${state}`} onClick={() => cycle(a.name)}
                  title={state === "req" ? "Obligatorio" : state === "opt" ? "Opcional" : "No aplica"}>
                  {state === "req" && <Icon name="shield" size={12} />}{a.label}{a.unit ? ` (${a.unit})` : ""}
                </button>
              );
            })}
          </div>
          <span className="muted small">¿Falta un atributo? Créalo en la pestaña «Atributos».</span>
        </div>

        <div className="builder-row">
          <div className="field grow">
            <label htmlFor="ct-title">Tipo en el título</label>
            <input id="ct-title" value={v.title_type} placeholder={levels[2] || "p. ej. Licuadora"} onChange={(e) => setV({ ...v, title_type: e.target.value })} />
          </div>
          <div className="field grow">
            <span className="field-label">Diferenciador del título</span>
            <div className="tchips">
              {[...v.required, ...v.optional].map((n) => (
                <button type="button" key={n} className={`tchip${v.title_differentiator.includes(n) ? " on" : ""}`}
                  onClick={() => setV({ ...v, title_differentiator: v.title_differentiator.includes(n) ? v.title_differentiator.filter((x) => x !== n) : [...v.title_differentiator, n] })}>
                  {label(n)}{unit(n) ? ` (${unit(n)})` : ""}
                </button>
              ))}
            </div>
          </div>
        </div>
        <p className="muted small" style={{ margin: "-8px 0 0" }}>
          Vista previa: <b>{v.title_type || levels[2] || "Tipo"} Marca Modelo{v.title_differentiator.length ? " " + v.title_differentiator.map((n) => `[${label(n)}]`).join(" ") : ""}</b>
        </p>

        <div className="field">
          <label htmlFor="ct-strong">Palabras que la identifican</label>
          <WordsInput id="ct-strong" value={v.strong} onChange={(strong) => setV({ ...v, strong })} placeholder="p. ej. licuadora" />
          <span className="muted small">Sin IA, una de estas palabras en la fila «Tipo» de la ficha, el título o el texto confirma la categoría.</span>
        </div>
        <div className="builder-row">
          <div className="field grow">
            <label htmlFor="ct-weak">Palabras que solo la sugieren</label>
            <WordsInput id="ct-weak" value={v.weak} onChange={(weak) => setV({ ...v, weak })} placeholder="p. ej. pantalla" />
          </div>
          <div className="field grow">
            <label htmlFor="ct-sup">Nombres equivalentes de proveedores</label>
            <WordsInput id="ct-sup" value={v.supplier_aliases} onChange={(supplier_aliases) => setV({ ...v, supplier_aliases })} placeholder="p. ej. Línea blanca" />
          </div>
        </div>
        {err && <div className="error" role="alert">{err}</div>}
      </div>
    </Modal>
  );
}

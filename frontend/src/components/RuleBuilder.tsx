import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { CustomKind, CustomRuleConfig, CustomRuleIn, PublicationRule, RulePreview, RulesCatalog } from "../api/types";
import { Icon, Modal, StatusChip, usd } from "./ui";

const KIND_INFO: Record<CustomKind, { icon: string; help: string }> = {
  rango: { icon: "chart", help: "Un valor numérico debe estar entre un mínimo y un máximo. Ej.: caminadoras con peso máximo de usuario ≥ 100 kg." },
  obligatorio: { icon: "check", help: "Exige datos además de los obligatorios de la taxonomía. Ej.: garantía en refrigeradoras." },
  prohibidas: { icon: "x", help: "Palabras o frases que no pueden aparecer. Ej.: «el mejor», «garantía de por vida»." },
  permitidos: { icon: "list", help: "Un dato solo puede tomar ciertos valores. Ej.: eficiencia energética A, A+ o A++." },
  ia: { icon: "spark", help: "Escribe la regla como se la explicarías a un revisor. La IA solo puede enviar a revisión y debe citar el texto." },
};

const splitList = (s: string) => s.split(/[\n,;]/).map((x) => x.trim()).filter(Boolean);

function suggestText(kind: CustomKind, c: CustomRuleConfig, cat: RulesCatalog): string {
  const label = (n?: string) => cat.attributes.find((a) => a.name === n)?.label ?? "";
  const unit = (n?: string) => cat.attributes.find((a) => a.name === n)?.unit ?? "";
  const scope = c.categories?.length
    ? ` en ${c.categories.map((id) => cat.categories.find((x) => x.category_id === id)?.leaf ?? id).join(", ")}` : "";
  switch (kind) {
    case "rango": {
      if (!c.attribute) return "";
      const u = unit(c.attribute) ? ` ${unit(c.attribute)}` : "";
      const r = c.min != null && c.max != null ? `entre ${c.min} y ${c.max}${u}` : c.min != null ? `de al menos ${c.min}${u}` : c.max != null ? `de hasta ${c.max}${u}` : "";
      return r ? `${label(c.attribute)} debe ser ${r}${scope}.` : "";
    }
    case "obligatorio":
      return c.attributes?.length ? `Todo producto${scope} debe indicar ${c.attributes.map(label).join(", ").toLowerCase()}.` : "";
    case "prohibidas":
      return c.words?.length ? `No se publican productos${scope} con ${c.words.map((w) => `«${w}»`).join(", ")}.` : "";
    case "permitidos":
      return c.attribute && c.values?.length ? `${label(c.attribute)}${scope} solo puede ser ${c.values.join(", ")}.` : "";
    case "ia":
      return c.instruction ?? "";
  }
}

export default function RuleBuilder({ catalog, rule, onClose, onSaved, onDelete }: {
  catalog: RulesCatalog; rule?: PublicationRule; onClose: () => void; onSaved: (r: PublicationRule) => void; onDelete?: () => void;
}) {
  const editing = !!rule;
  const [kind, setKind] = useState<CustomKind | null>(rule && rule.kind !== "sistema" ? rule.kind : null);
  const [topic, setTopic] = useState(rule?.topic ?? "");
  const [text, setText] = useState(rule?.text ?? "");
  const [textTouched, setTextTouched] = useState(editing);
  const [effect, setEffect] = useState<"bloquea" | "informa">(rule?.effect === "informa" ? "informa" : "bloquea");
  const [cfg, setCfg] = useState<CustomRuleConfig>(rule?.config ?? { fields: ["titulo", "descripcion", "proveedor"] });
  const [wordsRaw, setWordsRaw] = useState((rule?.config.words ?? []).join("\n"));
  const [valuesRaw, setValuesRaw] = useState((rule?.config.values ?? []).join(", "));
  const [preview, setPreview] = useState<RulePreview | null>(null);
  const [busy, setBusy] = useState<"" | "preview" | "save">("");
  const [err, setErr] = useState<string | null>(null);

  const config: CustomRuleConfig = { ...cfg, words: splitList(wordsRaw), values: splitList(valuesRaw) };
  const body = (): CustomRuleIn => ({
    kind: kind!, topic, effect: kind === "ia" ? "bloquea" : effect, config,
    text: textTouched ? text : suggestText(kind!, config, catalog),
  });
  const shownText = textTouched ? text : (kind ? suggestText(kind, config, catalog) : "");

  const attrs = useMemo(() => {
    const cats = cfg.categories ?? [];
    return catalog.attributes.filter((a) => !cats.length || a.categories.some((c) => cats.includes(c)));
  }, [catalog, cfg.categories]);
  const numeric = attrs.filter((a) => a.type === "número" || a.type === "entero");
  const unit = catalog.attributes.find((a) => a.name === cfg.attribute)?.unit;

  function set(patch: Partial<CustomRuleConfig>) {
    setCfg((c) => ({ ...c, ...patch }));
    setPreview(null);
  }
  function toggle(key: "categories" | "suppliers" | "attributes" | "fields", value: string) {
    const list = cfg[key] ?? [];
    set({ [key]: list.includes(value) ? list.filter((x) => x !== value) : [...list, value] });
  }

  async function act(what: "preview" | "save") {
    setBusy(what);
    setErr(null);
    try {
      if (what === "preview") setPreview(await api.previewRule(body()));
      else onSaved(editing ? await api.replaceRule(rule!.rule_id, body()) : await api.createRule(body()));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy("");
    }
  }

  if (!kind) {
    return (
      <Modal title="Nueva regla de contenido" onClose={onClose} wide>
        <p className="muted" style={{ marginTop: 0 }}>Elige qué tipo de control necesitas. Después defines a qué productos aplica y qué pasa si no se cumple.</p>
        <div className="kind-grid">
          {(Object.keys(catalog.kinds) as CustomKind[]).map((k) => (
            <button type="button" key={k} className="kind-card" onClick={() => setKind(k)}>
              <span className={`kind-icon${k === "ia" ? " ia" : ""}`}><Icon name={KIND_INFO[k].icon} size={18} /></span>
              <b>{catalog.kinds[k]}</b>
              <span className="muted small">{KIND_INFO[k].help}</span>
            </button>
          ))}
        </div>
      </Modal>
    );
  }

  return (
    <Modal title={editing ? `${rule!.rule_id} · ${catalog.kinds[kind]}` : catalog.kinds[kind]} onClose={onClose} wide footer={
      <>
        {!editing && <button type="button" className="btn" onClick={() => setKind(null)} style={{ marginRight: "auto" }}><Icon name="left" size={16} />Otro tipo</button>}
        {editing && onDelete && <button type="button" className="btn btn-danger" onClick={onDelete} style={{ marginRight: "auto" }}><Icon name="x" size={16} />Eliminar regla</button>}
        <button type="button" className="btn" onClick={onClose}>Cancelar</button>
        <button type="button" className="btn btn-primary" onClick={() => act("save")} disabled={!!busy}>
          {busy === "save" ? "Guardando…" : editing ? "Guardar cambios" : "Crear regla"}
        </button>
      </>
    }>
      <p className="muted small" style={{ marginTop: 0 }}>{KIND_INFO[kind].help}</p>
      <div className="builder">
        <div className="field">
          <label htmlFor="rb-topic">Nombre</label>
          <input id="rb-topic" value={topic} maxLength={64} placeholder="p. ej. Potencia mínima en licuadoras" onChange={(e) => setTopic(e.target.value)} />
        </div>

        {kind === "rango" && (
          <div className="builder-row">
            <div className="field grow">
              <label htmlFor="rb-attr">Dato</label>
              <select id="rb-attr" value={cfg.attribute ?? ""} onChange={(e) => set({ attribute: e.target.value })}>
                <option value="">Elige un dato numérico</option>
                {numeric.map((a) => <option key={a.name} value={a.name}>{a.label}{a.unit ? ` (${a.unit})` : ""}</option>)}
              </select>
            </div>
            {(["min", "max"] as const).map((k) => (
              <div className="field" key={k}>
                <label htmlFor={`rb-${k}`}>{k === "min" ? "Mínimo" : "Máximo"}</label>
                <div className="input-unit">
                  <input id={`rb-${k}`} type="number" step="any" value={cfg[k] ?? ""} placeholder="Sin límite"
                    onChange={(e) => set({ [k]: e.target.value === "" ? null : Number(e.target.value) })} />
                  {unit && <span>{unit}</span>}
                </div>
              </div>
            ))}
          </div>
        )}

        {kind === "obligatorio" && (
          <div className="field">
            <span className="field-label">Datos que deben estar</span>
            <div className="tchips">
              {attrs.map((a) => (
                <button type="button" key={a.name} className={`tchip${cfg.attributes?.includes(a.name) ? " on" : ""}`} onClick={() => toggle("attributes", a.name)}>{a.label}</button>
              ))}
            </div>
            <span className="muted small">Si eliges categorías abajo, solo se muestran sus datos.</span>
          </div>
        )}

        {kind === "prohibidas" && (
          <div className="builder-row">
            <div className="field grow">
              <label htmlFor="rb-words">Palabras o frases</label>
              <textarea id="rb-words" rows={3} value={wordsRaw} placeholder={"el mejor\ngarantía de por vida"} onChange={(e) => { setWordsRaw(e.target.value); setPreview(null); }} />
              <span className="muted small">Una por línea o separadas por comas. No distingue mayúsculas ni tildes.</span>
            </div>
            <div className="field">
              <span className="field-label">Buscar en</span>
              <div className="checks">
                {Object.entries(catalog.fields).map(([k, label]) => (
                  <label key={k}><input type="checkbox" checked={cfg.fields?.includes(k) ?? false} onChange={() => toggle("fields", k)} />{label.replace(/^(el|la|los) /, "")}</label>
                ))}
              </div>
            </div>
          </div>
        )}

        {kind === "permitidos" && (
          <div className="builder-row">
            <div className="field">
              <label htmlFor="rb-attr2">Dato</label>
              <select id="rb-attr2" value={cfg.attribute ?? ""} onChange={(e) => set({ attribute: e.target.value })}>
                <option value="">Elige un dato</option>
                {attrs.map((a) => <option key={a.name} value={a.name}>{a.label}</option>)}
              </select>
            </div>
            <div className="field grow">
              <label htmlFor="rb-values">Valores permitidos</label>
              <input id="rb-values" value={valuesRaw} placeholder="A, A+, A++" onChange={(e) => { setValuesRaw(e.target.value); setPreview(null); }} />
            </div>
          </div>
        )}

        {kind === "ia" && (
          <div className="field">
            <label htmlFor="rb-instr">La regla, en tus palabras</label>
            <textarea id="rb-instr" rows={3} value={cfg.instruction ?? ""} maxLength={600}
              placeholder="p. ej. La descripción no debe prometer resultados de salud ni usar superlativos como «el mejor»."
              onChange={(e) => set({ instruction: e.target.value })} />
            <span className="muted small">Se evalúa solo al procesar con IA. Si la IA no cita un texto verificable, el producto igual va a revisión con esa advertencia.</span>
          </div>
        )}

        <div className="field">
          <span className="field-label">Aplica a</span>
          <div className="tchips">
            <button type="button" className={`tchip${!cfg.categories?.length ? " on" : ""}`} onClick={() => set({ categories: [] })}>Todas las categorías</button>
            {catalog.categories.map((c) => (
              <button type="button" key={c.category_id} title={c.path} className={`tchip${cfg.categories?.includes(c.category_id) ? " on" : ""}`}
                onClick={() => toggle("categories", c.category_id)}>{c.leaf}</button>
            ))}
          </div>
          {catalog.suppliers.length > 0 && (
            <div className="tchips" style={{ marginTop: 6 }}>
              <button type="button" className={`tchip${!cfg.suppliers?.length ? " on" : ""}`} onClick={() => set({ suppliers: [] })}>Todos los proveedores</button>
              {catalog.suppliers.map((s) => (
                <button type="button" key={s} className={`tchip${cfg.suppliers?.includes(s) ? " on" : ""}`} onClick={() => toggle("suppliers", s)}>{s}</button>
              ))}
            </div>
          )}
        </div>

        {kind !== "ia" && (
          <div className="field">
            <span className="field-label">Si no se cumple</span>
            <div className="seg">
              <button type="button" className={effect === "bloquea" ? "on" : ""} onClick={() => setEffect("bloquea")}><Icon name="alert" size={14} />Enviar a revisión</button>
              <button type="button" className={effect === "informa" ? "on" : ""} onClick={() => setEffect("informa")}><Icon name="dot" size={14} />Solo dejar una nota</button>
            </div>
          </div>
        )}

        <div className="field">
          <label htmlFor="rb-text">Qué exige la regla <span className="muted small">· lo que leen los revisores</span></label>
          <textarea id="rb-text" rows={2} value={shownText} onChange={(e) => { setText(e.target.value); setTextTouched(true); }} />
        </div>

        <div className="preview-box">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <div>
              <b>Probar con el último procesamiento</b>
              <div className="muted small">Muestra qué productos no la cumplirían, sin guardar nada.</div>
            </div>
            <button type="button" className="btn btn-sm" onClick={() => act("preview")} disabled={!!busy}>
              <Icon name="play" size={14} />{busy === "preview" ? "Probando…" : "Probar"}
            </button>
          </div>
          {preview && (
            <div className="preview-result">
              <p>
                {preview.in_scope === 0 ? "Ningún producto del último procesamiento está en el alcance de la regla."
                  : preview.hits.length === 0 ? `Los ${preview.evaluated} productos evaluados la cumplen.`
                  : <><b>{new Set(preview.hits.map((h) => h.product_id)).size} de {preview.evaluated}</b> productos no la cumplen
                    {!!preview.newly_blocked && <> · {preview.newly_blocked} hoy aprobado{preview.newly_blocked === 1 ? "" : "s"} pasaría{preview.newly_blocked === 1 ? "" : "n"} a revisión</>}.</>}
                {!!preview.cost_usd && <span className="muted small"> · prueba con IA: {usd(preview.cost_usd)}</span>}
              </p>
              {preview.note && <p className="muted small">{preview.note}</p>}
              {preview.hits.length > 0 && (
                <ul className="preview-hits">
                  {preview.hits.slice(0, 8).map((h, i) => (
                    <li key={i}>
                      <Link to={`/productos/${h.product_id}`} target="_blank" className="cell-id">{h.product_id}</Link>
                      <StatusChip status={h.status} />
                      <span>{h.message}</span>
                    </li>
                  ))}
                  {preview.hits.length > 8 && <li className="muted small">y {preview.hits.length - 8} más</li>}
                </ul>
              )}
            </div>
          )}
        </div>
        {err && <div className="error" role="alert">{err}</div>}
      </div>
    </Modal>
  );
}

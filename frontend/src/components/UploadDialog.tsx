import { useRef, useState, type DragEvent } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { MappingRequest } from "../api/types";
import { useRuns } from "./runs";
import { Icon, Modal, formatSize } from "./ui";

const ACCEPT = [".xlsx", ".pdf", ".txt", ".eml", ".zip"];
const KIND: Record<string, [string, string]> = {
  xlsx: ["sheet", "Alta del proveedor"],
  pdf: ["doc", "Ficha técnica"],
  txt: ["mail", "Aclaración"],
  eml: ["mail", "Aclaración"],
  zip: ["folder", "Paquete comprimido"],
};

const ext = (name: string) => name.split(".").pop()?.toLowerCase() ?? "";

export default function UploadDialog({ onClose }: { onClose: () => void }) {
  const { start, llm } = useRuns();
  const navigate = useNavigate();
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [name, setName] = useState("");
  const [mode, setMode] = useState<"llm" | "no-llm">(llm.available ? "llm" : "no-llm");
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [need, setNeed] = useState<MappingRequest | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});

  function add(list: FileList | null) {
    if (!list) return;
    const incoming = [...list];
    const rejected = incoming.filter((f) => !ACCEPT.includes(`.${ext(f.name)}`));
    setError(rejected.length ? `No se admite ${rejected.map((f) => f.name).join(", ")}. Usa .xlsx, .pdf, .txt, .eml o .zip.` : null);
    setFiles((prev) => {
      const names = new Set(prev.map((f) => f.name));
      return [...prev, ...incoming.filter((f) => ACCEPT.includes(`.${ext(f.name)}`) && !names.has(f.name))];
    });
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    add(e.dataTransfer.files);
  }

  const hasExcel = files.some((f) => ext(f.name) === "xlsx" || ext(f.name) === "zip");

  async function submit() {
    if (!files.length) return setError("Agrega los archivos del paquete.");
    if (!hasExcel) return setError("Falta el Excel de alta de productos (.xlsx), o súbelo todo en un .zip.");
    setBusy(true);
    setError(null);
    try {
      const pkg = need ? await api.confirmMapping(need.token, mapping, name) : await api.upload(files, name);
      await start(pkg.id, mode);
      onClose();
      navigate("/cargas");
    } catch (e) {
      const data = e instanceof ApiError ? (e.data as MappingRequest | undefined) : undefined;
      if (data?.code === "needs_mapping") {
        setNeed(data);
        setMapping(data.proposal);
      } else {
        setError((e as Error).message);
      }
    } finally {
      setBusy(false);
    }
  }

  if (need) {
    const used = new Set(Object.values(mapping).filter(Boolean));
    const col = (h: string) => need.headers.indexOf(h);
    const missing = need.fields.filter((f) => f.required && !mapping[f.key]);
    return (
      <Modal title="Asocia las columnas del Excel" onClose={onClose} wide footer={
        <>
          <button type="button" className="btn" onClick={() => setNeed(null)} disabled={busy} style={{ marginRight: "auto" }}><Icon name="left" size={16} />Volver</button>
          <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancelar</button>
          <button type="button" className="btn btn-brand" onClick={submit} disabled={busy || missing.length > 0}>
            <Icon name="check" size={18} />{busy ? "Procesando…" : "Guardar formato y procesar"}
          </button>
        </>
      }>
        <p className="muted" style={{ margin: 0 }}>
          La hoja «{need.sheet}» trae columnas con otros nombres. Indica dónde está cada dato; el formato se guarda
          y los próximos Excel con estas mismas columnas se leen sin preguntar.
          {need.proposed_by_ai && <> <span className="ai-note"><Icon name="spark" size={13} />La IA propuso las columnas: revísalas.</span></>}
        </p>
        <div className="map-table">
          <div className="map-head"><span>Dato de Altara</span><span>Columna del Excel</span><span>Ejemplo</span></div>
          {need.fields.map((f) => {
            const h = mapping[f.key] ?? "";
            const sample = h ? need.samples.map((r) => r[col(h)]).find(Boolean) : "";
            return (
              <div key={f.key} className={`map-row${f.required && !h ? " missing" : ""}`}>
                <label htmlFor={`map-${f.key}`}>{f.label}{f.required && <span className="req" title="Obligatorio">*</span>}</label>
                <select id={`map-${f.key}`} value={h} onChange={(e) => setMapping({ ...mapping, [f.key]: e.target.value })}>
                  <option value="">{f.required ? "Elige una columna" : "No viene en el Excel"}</option>
                  {need.headers.map((x) => <option key={x} value={x} disabled={used.has(x) && x !== h}>{x}</option>)}
                </select>
                <span className="muted small map-sample" title={sample}>{sample || "—"}</span>
              </div>
            );
          })}
        </div>
        {missing.length > 0 && <div className="hint">Faltan datos obligatorios: {missing.map((f) => f.label).join(", ")}.</div>}
        {error && <div className="error" role="alert">{error}</div>}
      </Modal>
    );
  }

  return (
    <Modal title="Cargar paquete de proveedor" onClose={onClose} wide footer={
      <>
        <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancelar</button>
        <button type="button" className="btn btn-brand" onClick={submit} disabled={busy}>
          <Icon name="upload" size={18} />{busy ? "Cargando…" : "Cargar y procesar"}
        </button>
      </>
    }>
      <div
        className={`dropzone${over ? " over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
        onClick={() => input.current?.click()}
        role="button" tabIndex={0}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
      >
        <span className="dz-icon"><Icon name="upload" size={22} /></span>
        <b>Arrastra los archivos aquí o haz clic para elegirlos</b>
        <span className="muted">Excel de alta, fichas técnicas en PDF y correos de aclaración (.txt o .eml) — sueltos o en un .zip</span>
        <input ref={input} type="file" multiple accept={ACCEPT.join(",")} hidden onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      </div>

      <div className="pkg-check">
        {([
          ["sheet", "Excel de alta", "obligatorio · uno por paquete", files.some((f) => /\.(xlsx|zip)$/i.test(f.name))],
          ["doc", "Fichas técnicas en PDF", "una por producto o un catálogo", files.some((f) => /\.(pdf|zip)$/i.test(f.name))],
          ["mail", "Correos de aclaración", "opcional · .txt o .eml", files.some((f) => /\.(txt|eml)$/i.test(f.name))],
        ] as const).map(([icon, title, sub, ok]) => (
          <div key={title} className={`pkg-item${ok ? " ok" : ""}`}>
            <Icon name={ok ? "check" : icon} size={16} />
            <span><b>{title}</b><small>{sub}</small></span>
          </div>
        ))}
      </div>
      <p className="muted small" style={{ margin: 0 }}>
        ¿El proveedor aún no tiene la plantilla? <a href={api.supplierTemplateUrl} download>Descárgala aquí</a>: trae las columnas que
        Altara reconoce y, por categoría, los datos que debe incluir la ficha técnica.
      </p>

      {files.length > 0 && (
        <ul className="file-list">
          {files.map((f) => {
            const [icon, kind] = KIND[ext(f.name)] ?? ["file", "Archivo"];
            return (
              <li key={f.name}>
                <Icon name={icon} size={18} />
                <span className="fl-name">{f.name}</span>
                <span className="muted">{kind} · {formatSize(f.size)}</span>
                <button type="button" className="ghost-btn" aria-label={`Quitar ${f.name}`}
                  onClick={() => setFiles(files.filter((x) => x !== f))}><Icon name="x" size={16} /></button>
              </li>
            );
          })}
        </ul>
      )}

      <div className="form-grid">
        <div className="field">
          <label htmlFor="pk-name">Nombre del paquete</label>
          <input id="pk-name" placeholder="Opcional · p. ej. Nexa, octubre" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="field">
          <span className="field-label">Procesamiento</span>
          <div className="choice">
            <label className={mode === "llm" ? "on" : ""} aria-disabled={!llm.available}>
              <input type="radio" name="mode" checked={mode === "llm"} disabled={!llm.available} onChange={() => setMode("llm")} />
              <Icon name="spark" size={18} />
              <span><b>Con IA</b><small>{llm.available ? `Lee y cita las fuentes · ${llm.model ?? "IA"}` : "No configurada en este servidor"}</small></span>
            </label>
            <label className={mode === "no-llm" ? "on" : ""}>
              <input type="radio" name="mode" checked={mode === "no-llm"} onChange={() => setMode("no-llm")} />
              <Icon name="shield" size={18} />
              <span><b>Sin IA</b><small>Solo reglas; sin costo</small></span>
            </label>
          </div>
        </div>
      </div>
      {error && <div className="error" role="alert">{error}</div>}
    </Modal>
  );
}

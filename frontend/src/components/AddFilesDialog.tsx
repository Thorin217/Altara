import { useRef, useState, type DragEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { AddFilesResult } from "../api/types";
import { useRuns } from "./runs";
import { Icon, Modal, formatSize } from "./ui";

const ACCEPT = [".pdf", ".txt", ".eml", ".zip"];
const ext = (n: string) => n.toLowerCase().split(".").pop() ?? "";

/** Fichas o correos que el proveedor envió después: se suman al paquete y se reprocesa. */
export default function AddFilesDialog({ pkg, onClose }: { pkg: { id: number; name: string }; onClose: () => void }) {
  const { start, llm, active } = useRuns();
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [mode, setMode] = useState<"llm" | "no-llm">(llm.available ? "llm" : "no-llm");
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<AddFilesResult | null>(null);

  function add(list: FileList | null) {
    if (!list) return;
    const incoming = [...list];
    const bad = incoming.filter((f) => !ACCEPT.includes(`.${ext(f.name)}`));
    setError(bad.length ? (bad.some((f) => ext(f.name) === "xlsx")
      ? "Un Excel nuevo es un paquete nuevo: usa «Cargar paquete». Aquí se agregan fichas y correos."
      : `No se admite ${bad.map((f) => f.name).join(", ")}. Usa .pdf, .txt, .eml o .zip.`) : null);
    setFiles((prev) => [...prev, ...incoming.filter((f) => ACCEPT.includes(`.${ext(f.name)}`) && !prev.some((p) => p.name === f.name))]);
  }

  async function submit() {
    if (!files.length) return setError("Agrega la ficha o el correo que llegó.");
    setBusy(true);
    setError(null);
    try {
      const res = await api.addPackageFiles(pkg.id, files);
      await start(pkg.id, mode, true);
      setDone(res);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <Modal title="Documentos agregados" onClose={onClose} footer={
        <>
          <button type="button" className="btn" onClick={onClose}>Cerrar</button>
          <Link className="btn btn-primary" to="/bandeja" onClick={onClose}><Icon name="inbox" size={16} />Ir a la bandeja</Link>
        </>
      }>
        <div className="stack" style={{ gap: 12 }}>
          <div className="pkg-item ok"><Icon name="check" size={16} />
            <span><b>{done.added.join(", ")}</b><small>se sumaron a {pkg.name}</small></span></div>
          <p style={{ margin: 0 }}>
            Corresponden a <b>{done.affected.join(", ")}</b>. El paquete se está reprocesando: esos productos se
            vuelven a evaluar con la información nueva y los demás conservan sus decisiones y su bitácora.
          </p>
          {done.warnings.length > 0 && <ul className="muted small">{done.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
        </div>
      </Modal>
    );
  }

  return (
    <Modal title={`Agregar documentos · ${pkg.name}`} onClose={onClose} wide footer={
      <>
        <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancelar</button>
        <button type="button" className="btn btn-primary" onClick={submit} disabled={busy || !!active}>
          <Icon name="upload" size={16} />{busy ? "Agregando…" : "Agregar y reprocesar"}
        </button>
      </>
    }>
      <p className="muted" style={{ marginTop: 0 }}>
        Para fichas técnicas o correos de aclaración que el proveedor envió después. Altara los asocia por SKU,
        modelo o nombre de archivo; las fechas de cada documento deciden qué dato es el vigente.
      </p>
      <div className={`dropzone${over ? " over" : ""}`} role="button" tabIndex={0}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e: DragEvent) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }}
        onClick={() => input.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}>
        <span className="dz-icon"><Icon name="upload" size={22} /></span>
        <b>Arrastra las fichas o correos nuevos</b>
        <span className="muted">.pdf, .txt o .eml — sueltos o en un .zip</span>
        <input ref={input} type="file" multiple accept={ACCEPT.join(",")} hidden onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      </div>
      {files.length > 0 && (
        <ul className="file-list">
          {files.map((f) => (
            <li key={f.name}>
              <Icon name={ext(f.name) === "pdf" ? "doc" : ext(f.name) === "zip" ? "folder" : "mail"} size={18} />
              <span className="fl-name">{f.name}</span>
              <span className="muted">{formatSize(f.size)}</span>
              <button type="button" className="ghost-btn" aria-label={`Quitar ${f.name}`} onClick={() => setFiles(files.filter((x) => x !== f))}><Icon name="x" size={16} /></button>
            </li>
          ))}
        </ul>
      )}
      <div className="choice">
        <label className={mode === "llm" ? "on" : ""} aria-disabled={!llm.available}>
          <input type="radio" name="amode" checked={mode === "llm"} disabled={!llm.available} onChange={() => setMode("llm")} />
          <Icon name="spark" size={18} /><span><b>Con IA</b><small>{llm.available ? llm.model : "No configurada en este servidor"}</small></span>
        </label>
        <label className={mode === "no-llm" ? "on" : ""}>
          <input type="radio" name="amode" checked={mode === "no-llm"} onChange={() => setMode("no-llm")} />
          <Icon name="shield" size={18} /><span><b>Sin IA</b><small>Solo reglas · sin costo</small></span>
        </label>
      </div>
      {active && <div className="hint">Hay un procesamiento en curso; espera a que termine para agregar documentos.</div>}
      {error && <div className="error" role="alert">{error}</div>}
    </Modal>
  );
}

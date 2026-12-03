import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { PackageRow, Run } from "../api/types";
import { useAuth } from "../components/auth";
import { useRuns } from "../components/runs";
import { IntakeFlow, TemplateButton } from "../components/IntakeFlow";
import AddFilesDialog from "../components/AddFilesDialog";
import {
  Chip, Icon, LoadState, Modal, Pagination, Progress, formatDate, formatDateTime, formatSize, usd, useLoad,
} from "../components/ui";

const ICON: Record<string, string> = { "Ficha técnica": "doc", "Aclaración del proveedor": "mail", "Alta del proveedor": "sheet" };

export function RunState({ run }: { run: Run | null }) {
  if (!run) return <span className="muted nowrap">Sin procesar</span>;
  if (run.state === "failed") return <Chip tone="warn" icon="alert">Con error</Chip>;
  if (run.state !== "done") return <Chip tone="info" icon="clock">Procesando</Chip>;
  return <Chip tone="ok" icon="check">Procesado</Chip>;
}

export function ModeLabel({ run }: { run: Pick<Run, "mode" | "model"> }) {
  return run.mode === "llm"
    ? <span className="row nowrap" style={{ gap: 6 }}><Icon name="spark" size={16} />Con IA <span className="muted">· {run.model}</span></span>
    : <span className="row nowrap" style={{ gap: 6 }}><Icon name="shield" size={16} />Sin IA</span>;
}

export default function Cargas() {
  const { active, version, openUpload } = useRuns();
  const [pkgPage, setPkgPage] = useState(1);
  const [runPage, setRunPage] = useState(1);
  const [processing, setProcessing] = useState<PackageRow | null>(null);
  const [filesOf, setFilesOf] = useState<number | null>(null);
  const [params, setParams] = useSearchParams();
  const [adding, setAdding] = useState<{ id: number; name: string } | null>(null);
  const packages = useLoad(() => api.packages({ p: pkgPage, size: 5 }), [pkgPage, version, active?.id]);
  const runs = useLoad(() => api.runs({ p: runPage, size: 8 }), [runPage, version, active?.id]);
  const current = useLoad(api.package, [version]);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Cargas</h1>
          <p className="muted">Paquetes de proveedores recibidos y su procesamiento.</p>
        </div>
        <div className="row" style={{ gap: 8 }}>
          <TemplateButton />
          <button type="button" className="btn btn-brand" onClick={openUpload}><Icon name="upload" size={18} />Cargar paquete</button>
        </div>
      </div>

      <IntakeFlow />

      {active && <ActiveRun run={active} />}

      <section className="section">
        <div className="card-head"><h2>Paquetes</h2><span className="muted">El paquete activo es el que muestran la bandeja y el catálogo</span></div>
        <LoadState loading={packages.loading && !packages.data} error={packages.error} />
        {packages.data && (
          <>
            <div className="table-wrap flat">
              <table className="grid">
                <thead><tr><th>Paquete</th><th>Productos</th><th>Cargado</th><th>Último procesamiento</th><th /></tr></thead>
                <tbody>
                  {packages.data.items.map((p) => (
                    <tr key={p.id}>
                      <td>
                        <div className="row" style={{ gap: 8 }}>
                          <b>{p.name}</b>
                          {p.active && <Chip tone="info" icon="dot">Activo</Chip>}
                          {p.origin === "ejemplo" && <Chip tone="neutro">Ejemplo</Chip>}
                        </div>
                        <div className="muted small">{p.suppliers.join(", ")}</div>
                      </td>
                      <td>{p.products}</td>
                      <td><div>{p.uploaded_by}</div><div className="muted small">{formatDateTime(p.created_at)}</div></td>
                      <td>
                        <RunState run={p.last_run} />
                        {p.last_run?.state === "done" && (
                          <div className="muted small">{p.last_run.summary.approved} aprobados · {p.last_run.summary.review} a revisión</div>
                        )}
                      </td>
                      <td className="actions">
                        <button type="button" className="btn btn-sm" onClick={() => setFilesOf(p.id)}>Archivos</button>
                        <button type="button" className="btn btn-sm" disabled={!!active} onClick={() => setAdding(p)}
                          title="Fichas o correos que llegaron después"><Icon name="plus" size={14} />Documentos</button>
                        <button type="button" className="btn btn-sm btn-primary" disabled={!!active} onClick={() => setProcessing(p)}>
                          <Icon name="play" size={14} />{p.last_run ? "Reprocesar" : "Procesar"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination page={packages.data.page} pages={packages.data.pages} total={packages.data.total}
              pageSize={packages.data.page_size} onPage={setPkgPage} noun="paquetes" />
          </>
        )}
      </section>

      <section className="section">
        <div className="card-head"><h2>Historial de procesamientos</h2><span className="muted">Resultado, costo y precisión de cada corrida</span></div>
        {runs.data && !runs.data.total && <p className="muted">Todavía no se ha procesado ningún paquete.</p>}
        {runs.data && runs.data.total > 0 && (
          <>
            <div className="table-wrap flat">
              <table className="grid">
                <thead><tr><th>#</th><th>Modo</th><th>Inició</th><th>Estado</th><th>Resultado</th><th>Costo</th><th>Precisión</th></tr></thead>
                <tbody>
                  {runs.data.items.map((r) => {
                    const ev = r.summary.evaluation;
                    return (
                      <tr key={r.id}>
                        <td className="cell-id">{r.id}</td>
                        <td><ModeLabel run={r} /></td>
                        <td><div>{r.started_by}</div><div className="muted small">{formatDateTime(r.started_at)}</div></td>
                        <td>
                          <RunState run={r} />
                          {r.state === "failed" && <div className="muted small" style={{ maxWidth: 260 }}>{r.error}</div>}
                        </td>
                        <td>{r.state === "done" ? <>{r.summary.approved} aprobados · {r.summary.review} a revisión</> : r.state === "failed" ? "—" : `${r.done} de ${r.total}`}</td>
                        <td>{r.state === "done" ? usd(r.summary.cost_usd) : "—"}</td>
                        <td>{ev ? <span className={ev.false_approvals ? "text-warn" : ""}>{ev.status_hits}/{ev.products} estados</span> : <span className="muted">—</span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pagination page={runs.data.page} pages={runs.data.pages} total={runs.data.total} pageSize={runs.data.page_size}
              onPage={setRunPage} noun="procesamientos" />
          </>
        )}
      </section>

      {current.data && current.data.warnings.length > 0 && (
        <div className="attention"><h2>Avisos de lectura del paquete activo</h2><ul>{current.data.warnings.map((w) => <li key={w}>{w}</li>)}</ul></div>
      )}

      <Formats />

      {processing && <ProcessDialog pkg={processing} onClose={() => setProcessing(null)} />}
      {filesOf !== null && <FilesDialog id={filesOf} onClose={() => setFilesOf(null)} />}
      {(adding || (params.get("agregar") && packages.data?.items.find((p) => p.active))) && (
        <AddFilesDialog pkg={adding ?? packages.data!.items.find((p) => p.active)!}
          onClose={() => { setAdding(null); if (params.get("agregar")) setParams({}); }} />
      )}
    </>
  );
}

function ActiveRun({ run }: { run: Run }) {
  return (
    <section className="section run-card" aria-live="polite">
      <div className="card-head">
        <div className="row" style={{ gap: 10 }}>
          <span className="spinner" aria-hidden="true" />
          <h2>{run.state === "queued" ? "Preparando el procesamiento" : `Procesando ${run.current}`}</h2>
        </div>
        <ModeLabel run={run} />
      </div>
      <Progress done={run.done} total={run.total} />
      <div className="row muted" style={{ justifyContent: "space-between" }}>
        <span>{run.done} de {run.total} productos · iniciado por {run.started_by}</span>
        <span>{run.mode === "llm" ? "La IA lee cada producto; el código verifica cada cita" : "Lectura por reglas"}</span>
      </div>
    </section>
  );
}

function ProcessDialog({ pkg, onClose }: { pkg: PackageRow; onClose: () => void }) {
  const { start, llm } = useRuns();
  const [mode, setMode] = useState<"llm" | "no-llm">(llm.available ? "llm" : "no-llm");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function go() {
    setBusy(true);
    setError(null);
    try {
      await start(pkg.id, mode);
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <Modal title={`${pkg.last_run ? "Reprocesar" : "Procesar"} ${pkg.name}`} onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Cancelar</button>
        <button type="button" className="btn btn-primary" onClick={go} disabled={busy}><Icon name="play" size={16} />{busy ? "Iniciando…" : "Procesar"}</button>
      </>
    }>
      <p className="muted" style={{ marginTop: 0 }}>
        Se procesan {pkg.products} productos con las reglas de contenido vigentes. Las decisiones de la corrida anterior quedan en su historial.
      </p>
      <div className="choice">
        <label className={mode === "llm" ? "on" : ""} aria-disabled={!llm.available}>
          <input type="radio" name="pmode" checked={mode === "llm"} disabled={!llm.available} onChange={() => setMode("llm")} />
          <Icon name="spark" size={18} />
          <span><b>Con IA</b><small>{llm.available ? `${llm.model} · unos segundos por producto` : "No configurada en este servidor"}</small></span>
        </label>
        <label className={mode === "no-llm" ? "on" : ""}>
          <input type="radio" name="pmode" checked={mode === "no-llm"} onChange={() => setMode("no-llm")} />
          <Icon name="shield" size={18} />
          <span><b>Sin IA</b><small>Solo reglas · inmediato y sin costo</small></span>
        </label>
      </div>
      {error && <div className="error" role="alert">{error}</div>}
    </Modal>
  );
}

function FilesDialog({ id, onClose }: { id: number; onClose: () => void }) {
  const { data, error, loading } = useLoad(() => api.packageById(id), [id]);
  return (
    <Modal title={data ? data.name : "Archivos del paquete"} onClose={onClose} wide>
      <LoadState loading={loading} error={error} />
      {data?.history && data.history.length > 0 && (
        <div className="hint" style={{ marginBottom: 12, display: "block" }}>
          <b>Documentos recibidos después de la carga</b>
          <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
            {data.history.map((e, i) => (
              <li key={i}>{formatDateTime(e.ts)} · {e.user} agregó {e.files.join(", ")} → {e.products.join(", ")}</li>
            ))}
          </ul>
        </div>
      )}
      {data && (
        <div className="table-wrap flat">
          <table className="grid">
            <thead><tr><th>Archivo</th><th>Tipo</th><th>Fecha</th><th>Productos</th></tr></thead>
            <tbody>
              {data.files.map((f) => (
                <tr key={f.name}>
                  <td><span className="row nowrap" style={{ gap: 10 }}><Icon name={ICON[f.kind] ?? "doc"} size={18} /><b>{f.name}</b></span>
                    <div className="muted small">{formatSize(f.size)}</div></td>
                  <td><Chip tone={f.kind === "Aclaración del proveedor" ? "info" : "neutro"}>{f.kind}</Chip></td>
                  <td className="nowrap">{f.date ? formatDate(f.date) : "—"}</td>
                  <td>
                    {f.products.length > 5
                      ? <span>{f.products.length} productos</span>
                      : f.products.map((p, i) => <span key={p}>{i ? ", " : ""}<Link to={`/catalogo/productos/${p}`} onClick={onClose}>{p}</Link></span>)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Modal>
  );
}

function Formats() {
  const { user } = useAuth();
  const { data, setData } = useLoad(api.formats);
  const [err, setErr] = useState<string | null>(null);
  if (!data?.length) return null;
  async function remove(id: number) {
    try {
      await api.deleteFormat(id);
      setData(data!.filter((f) => f.id !== id));
    } catch (e) {
      setErr((e as Error).message);
    }
  }
  return (
    <section className="section">
      <div className="card-head"><h2>Formatos de Excel guardados</h2><span className="muted">Columnas asociadas a mano; se reconocen solos la próxima vez</span></div>
      <ul className="formats">
        {data.map((f) => (
          <li key={f.id}>
            <div>
              <b>Hoja «{f.sheet}»</b>
              <div className="muted small">{f.columns.map((c) => `${c.field} ← «${c.header}»`).join(" · ")}</div>
              <div className="muted small">Guardado por {f.created_by} · {formatDateTime(f.created_at)}</div>
            </div>
            {user?.role === "admin" && <button type="button" className="btn btn-sm" onClick={() => remove(f.id)}><Icon name="x" size={14} />Olvidar</button>}
          </li>
        ))}
      </ul>
      {err && <div className="error" role="alert">{err}</div>}
    </section>
  );
}

import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Run } from "../api/types";
import { useRuns } from "../components/runs";
import { Chip, Empty, Icon, LoadState, REASON_LABEL, formatDateTime, usd, useLoad } from "../components/ui";

const CONTROLS: [string, string][] = [
  ["status", "Estado (aprobado / revisión)"], ["category", "Categoría"], ["category_changed", "Reclasificación"],
  ["missing", "Faltantes"], ["conflicts", "Conflictos"], ["corrections", "Correcciones del proveedor"],
  ["reasons", "Motivos de revisión"], ["attributes", "Valores clave"], ["title", "Título sin datos superados"],
];

const REASON = REASON_LABEL;

export default function Calidad() {
  const { version } = useRuns();
  const { data, error, loading } = useLoad(() => api.runs({ size: 100 }), [version]);
  const done = (data?.items ?? []).filter((r) => r.state === "done");
  const last = (mode: Run["mode"]) => done.find((r) => r.mode === mode && r.summary.evaluation) ?? done.find((r) => r.mode === mode);
  const llm = last("llm");
  const base = last("no-llm");
  const main = done[0];

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Calidad y costo</h1>
          <p className="muted">Precisión frente a la revisión de referencia y costo de procesamiento por producto.</p>
        </div>
      </div>
      <LoadState loading={loading} error={error} />
      {data && !main && <Empty title="Aún no hay resultados"><p>Aparecerán cuando termine el primer procesamiento.</p></Empty>}
      {main && (
        <>
          <div className="stat-cards">
            {[llm, base].filter(Boolean).map((r) => {
              const ev = r!.summary.evaluation;
              return (
                <div className="stat" key={r!.id}>
                  <div className="stat-top">
                    <span>{r!.mode === "llm" ? "Con IA" : "Sin IA"}</span>
                    <span className={`pill ${ev && !ev.false_approvals ? "pill-ok" : "pill-warn"}`}>
                      {ev ? `${ev.false_approvals} aprobados indebidos` : "Sin referencia"}
                    </span>
                  </div>
                  <div className="stat-value">{ev ? `${Math.round((ev.status_hits / ev.products) * 100)}%` : "—"}</div>
                  <div className="stat-foot">{ev ? `${ev.status_hits} de ${ev.products} estados correctos` : "Paquete sin resultado esperado"}</div>
                  <div className="stat-sub">Corrida #{r!.id} · {formatDateTime(r!.finished_at)}</div>
                </div>
              );
            })}
            <div className="stat">
              <div className="stat-top"><span>Costo por producto</span><span className="pill"><Icon name="spark" size={14} />Con IA</span></div>
              <div className="stat-value">{llm ? usd(llm.summary.cost_per_product) : "—"}</div>
              <div className="stat-foot">{llm ? `${(llm.summary.tokens_in ?? 0).toLocaleString("es")} tokens de entrada · ${(llm.summary.tokens_out ?? 0).toLocaleString("es")} de salida` : "Procesa con IA para medirlo"}</div>
              <div className="stat-sub">{llm ? `${((llm.summary.latency_ms_avg ?? 0) / 1000).toFixed(1)} s por producto en promedio` : ""}</div>
            </div>
            <div className="stat">
              <div className="stat-top"><span>Proyección mensual</span><span className="pill">{(llm?.summary.projection?.products_per_month ?? 10000).toLocaleString("es")} productos</span></div>
              <div className="stat-value">{llm ? usd(llm.summary.projection?.cost_usd) : "—"}</div>
              <div className="stat-foot">Al costo medido en este paquete</div>
              <div className="stat-sub">Sin IA el costo es cero, con menor cobertura de redacción</div>
            </div>
          </div>

          {(llm?.summary.evaluation || base?.summary.evaluation) && (
            <section className="section">
              <div className="card-head"><h2>Aciertos por control</h2><span className="muted">Contra el resultado esperado del caso</span></div>
              <div className="table-wrap flat">
                <table className="grid">
                  <thead><tr><th>Control</th>{llm && <th>Con IA</th>}{base && <th>Sin IA</th>}</tr></thead>
                  <tbody>
                    {CONTROLS.map(([k, label]) => (
                      <tr key={k}>
                        <td>{label}</td>
                        {[llm, base].filter(Boolean).map((r) => {
                          const ev = r!.summary.evaluation;
                          const hit = ev?.hits[k];
                          return <td key={r!.id}>{ev ? <Score hit={hit ?? 0} total={ev.products} /> : "—"}</td>;
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {[llm, base].filter((r) => r?.summary.evaluation?.failures.length).map((r) => (
            <section className="section" key={`f${r!.id}`}>
              <div className="card-head"><h2>Diferencias {r!.mode === "llm" ? "con IA" : "sin IA"}</h2><span className="muted">Productos donde algún control no coincide</span></div>
              <ul className="diffs">
                {r!.summary.evaluation!.failures.map((f) => (
                  <li key={f.product_id}>
                    <Link to={`/productos/${f.product_id}`} className="cell-id">{f.product_id}</Link>
                    <span>{f.failed.map((x) => CONTROLS.find(([k]) => k === x)?.[1] ?? x).join(" · ")}</span>
                    <span className="muted small">{f.note}</span>
                  </li>
                ))}
              </ul>
            </section>
          ))}

          <section className="section">
            <div className="card-head"><h2>Motivos de revisión</h2><span className="muted">Último procesamiento</span></div>
            <div className="reason-grid">
              {Object.entries(main.summary.by_reason ?? {}).sort((a, b) => b[1] - a[1]).map(([k, n]) => (
                <div key={k} className="reason-cell"><b>{n}</b><span>{REASON[k] ?? k}</span></div>
              ))}
              <div className="reason-cell"><b>{main.summary.corrections ?? 0}</b><span>Corregidos por el proveedor</span></div>
              <div className="reason-cell"><b>{main.summary.conversions ?? 0}</b><span>Conversiones de unidades</span></div>
              <div className="reason-cell"><b>{main.summary.reclassified ?? 0}</b><span>Reclasificados</span></div>
            </div>
          </section>
        </>
      )}
    </>
  );
}

function Score({ hit, total }: { hit: number; total: number }) {
  const ok = hit === total;
  return (
    <span className="row nowrap" style={{ gap: 8 }}>
      <Chip tone={ok ? "ok" : "warn"} icon={ok ? "check" : "alert"}>{hit}/{total}</Chip>
      <span className="muted">{Math.round((hit / total) * 100)}%</span>
    </span>
  );
}

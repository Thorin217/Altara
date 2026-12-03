import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useRuns } from "./runs";
import { Icon } from "./ui";

export function TemplateButton({ small }: { small?: boolean }) {
  return (
    <a className={`btn${small ? " btn-sm" : ""}`} href={api.supplierTemplateUrl} download>
      <Icon name="download" size={small ? 14 : 16} />Descargar plantilla
    </a>
  );
}

/** Cómo llega un producto a Altara: de la plantilla al catálogo, en cuatro pasos. */
export function IntakeFlow() {
  const { openUpload } = useRuns();
  const steps = [
    { icon: "sheet", title: "Envía la plantilla", text: "Excel de alta con las columnas y las categorías vigentes.", action: <TemplateButton small /> },
    { icon: "doc", title: "El proveedor la llena", text: "Una fila por producto, más la ficha técnica en PDF y sus correos de aclaración." },
    { icon: "upload", title: "Carga el paquete", text: "Excel, PDF y correos, sueltos o en un .zip.",
      action: <button type="button" className="btn btn-sm" onClick={openUpload}><Icon name="upload" size={14} />Cargar</button> },
    { icon: "check", title: "Revisa lo dudoso", text: "Altara aprueba lo respaldado y deja en la bandeja lo que necesita una persona.",
      action: <Link className="btn btn-sm" to="/bandeja"><Icon name="inbox" size={14} />Bandeja</Link> },
  ];
  return (
    <section className="section intake" aria-label="Cómo llega un producto a Altara">
      <ol className="intake-steps">
        {steps.map((s, i) => (
          <li key={s.title}>
            <span className="intake-n">{i + 1}</span>
            <div className="intake-body">
              <span className="intake-icon"><Icon name={s.icon} size={18} /></span>
              <b>{s.title}</b>
              <span className="muted small">{s.text}</span>
              {s.action && <div className="intake-action">{s.action}</div>}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

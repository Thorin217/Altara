import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { AttributeStatus, AttributeSpec, Evidence, Status } from "../api/types";
import { api, ApiError } from "../api/client";

// ---------- iconos (trazos de 24 px, como en el diseño) ----------
const paths: Record<string, ReactNode> = {
  home: <><path d="M4 11l8-7 8 7" /><path d="M6 10v10h12V10" /></>,
  list: <><path d="M8 6h13M8 12h13M8 18h13" /><path d="M3 6h.01M3 12h.01M3 18h.01" /></>,
  chart: <><path d="M5 20V10" /><path d="M12 20V4" /><path d="M19 20v-7" /></>,
  upload: <><path d="M12 16V4" /><path d="M7 9l5-5 5 5" /><path d="M4 20h16" /></>,
  tag: <><path d="M3 12V3h9l9 9-9 9z" /><path d="M7.5 7.5h.01" /></>,
  doc: <><path d="M6 3h8l4 4v14H6z" /><path d="M14 3v4h4" /></>,
  check: <path d="M5 12l5 5L20 7" />,
  alert: <><path d="M12 3l10 18H2z" /><path d="M12 10v5M12 18h.01" /></>,
  swap: <><path d="M7 7h13l-3-3M17 17H4l3 3" /></>,
  dot: <circle cx="12" cy="12" r="4" />,
  chev: <path d="M6 9l6 6 6-6" />,
  help: <><circle cx="12" cy="12" r="9" /><path d="M9.5 9.5a2.5 2.5 0 015 .5c0 1.5-2.5 2-2.5 3.5" /><path d="M12 17.5h.01" /></>,
  inbox: <><path d="M3 13l3-8h12l3 8" /><path d="M3 13v6h18v-6h-5l-1 3H9l-1-3z" /></>,
  sidebar: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M9 4v16" /></>,
  logout: <><path d="M15 4h4v16h-4" /><path d="M10 8l-4 4 4 4" /><path d="M6 12h10" /></>,
  folder: <path d="M3 6h6l2 3h10v10H3z" />,
  download: <><path d="M12 4v12" /><path d="M7 11l5 5 5-5" /><path d="M4 20h16" /></>,
  mail: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 7l9 6 9-6" /></>,
  sheet: <><rect x="4" y="3" width="16" height="18" rx="2" /><path d="M4 9h16M4 15h16M10 3v18" /></>,
  shield: <path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z" />,
  wand: <><path d="M4 20L16 8" /><path d="M14 4l1 2 2 1-2 1-1 2-1-2-2-1 2-1z" /></>,
  filter: <path d="M4 5h16l-6 8v6l-4-2v-4z" />,
  play: <path d="M7 5l12 7-12 7z" />,
  plus: <path d="M12 5v14M5 12h14" />,
  x: <path d="M6 6l12 12M18 6L6 18" />,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
  edit: <><path d="M4 20h4L19 9l-4-4L4 16z" /><path d="M13 7l4 4" /></>,
  search: <><circle cx="11" cy="11" r="6" /><path d="M20 20l-4.5-4.5" /></>,
  refresh: <><path d="M20 11a8 8 0 10-2.3 5.7" /><path d="M20 5v6h-6" /></>,
  left: <path d="M15 6l-6 6 6 6" />,
  right: <path d="M9 6l6 6-6 6" />,
  spark: <><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z" /><path d="M19 17l.7 1.8 1.8.7-1.8.7L19 22l-.7-1.8-1.8-.7 1.8-.7z" /></>,
  lock: <><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V8a4 4 0 018 0v3" /></>,
  file: <><path d="M6 3h8l4 4v14H6z" /><path d="M14 3v4h4" /></>,
  truck: <><path d="M3 6h11v10H3z" /><path d="M14 10h4l3 3v3h-7" /><circle cx="7" cy="18" r="2" /><circle cx="17" cy="18" r="2" /></>,
};

export function Icon({ name, size = 20 }: { name: keyof typeof paths | string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={{ flex: "none" }}>
      {paths[name]}
    </svg>
  );
}

export function LogoMark({ size = 34 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 120 120" aria-hidden="true">
      <rect width="120" height="120" rx="28" fill="#B21F2D" />
      <path d="M32 94 L60 28 L88 94" fill="none" stroke="#FFFFFF" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M44 70 L56 82 L78 58" fill="none" stroke="#86CFDA" strokeWidth="9" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

// ---------- chips: icono + texto + color (el color nunca es el único aviso) ----------
type Tone = "ok" | "warn" | "info" | "neutro";

export function Chip({ tone, icon, children }: { tone: Tone; icon?: string; children: ReactNode }) {
  return (
    <span className={`chip chip-${tone}`}>
      {icon && <Icon name={icon} size={14} />}
      {children}
    </span>
  );
}

export function StatusChip({ status }: { status: Status }) {
  return status === "APROBADO"
    ? <Chip tone="ok" icon="check">Aprobado</Chip>
    : <Chip tone="warn" icon="alert">Revisión humana</Chip>;
}

const ATTR: Record<AttributeStatus, [Tone, string, string]> = {
  ok: ["neutro", "dot", "OK"],
  corregido_por_aclaracion: ["info", "swap", "Corregido"],
  convertido: ["info", "swap", "Convertido"],
  en_conflicto: ["warn", "alert", "En conflicto"],
};

export function AttrChip({ status }: { status: AttributeStatus }) {
  const [tone, icon, label] = ATTR[status];
  return <Chip tone={tone} icon={icon}>{label}</Chip>;
}

export function Confidence({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  return (
    <div className="conf">
      <span style={{ fontWeight: 600, width: 38 }}>{pct}%</span>
      <span className={`conf-bar${pct < 90 ? " low" : ""}`} aria-hidden="true"><span style={{ width: `${pct}%` }} /></span>
    </div>
  );
}

// ---------- evidencia ----------
export const SOURCE_LABEL: Record<Evidence["source_type"], string> = {
  excel_titulo: "Excel, título del proveedor",
  excel_texto_libre: "Excel, texto libre",
  excel_campo: "Excel, campo",
  ficha_pdf: "Ficha técnica (PDF)",
  correo: "Correo del proveedor",
  imagen: "Imagen",
};

export function formatDate(iso?: string | null) {
  if (!iso) return "";
  const [y, m, d] = iso.split("-");
  const mon = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"][Number(m) - 1];
  return `${d}-${mon}-${y}`;
}

export function EvidenceQuote({ e }: { e: Evidence }) {
  return (
    <div className="quote">
      <q>{e.quote}</q>
      <small>
        {SOURCE_LABEL[e.source_type]} · {e.doc_id} · {e.location}
        {e.doc_date ? ` · ${formatDate(e.doc_date)}` : ""}
      </small>
    </div>
  );
}

// ---------- estados de carga ----------
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | Error | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    fn()
      .then((d) => alive && (setData(d), setError(null)))
      .catch((e) => alive && setError(e))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { data, error, loading, setData };
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="card empty">
      <h2>{title}</h2>
      {children}
    </div>
  );
}

export function LoadState({ loading, error }: { loading: boolean; error: Error | null }) {
  if (loading) return <p className="muted">Cargando…</p>;
  if (error instanceof ApiError && error.status === 404)
    return (
      <Empty title="No hay productos para revisar">
        <p>Cuando cargues un paquete de proveedor, los productos aparecerán aquí.</p>
        <div className="row" style={{ gap: 8, justifyContent: "center" }}>
          <a className="btn" href="/api/supplier-template" download><Icon name="download" size={16} />Descargar plantilla</a>
          <Link className="btn btn-primary" to="/cargas">Cargar un paquete</Link>
        </div>
      </Empty>
    );
  if (error) return <div className="error">No se pudo cargar: {error.message}</div>;
  return null;
}

// ---------- nombres visibles de atributos (de la plantilla de cada categoría) ----------
let labelCache: Promise<Record<string, AttributeSpec>> | null = null;

export function useAttributeSpecs() {
  const [specs, setSpecs] = useState<Record<string, AttributeSpec>>({});
  useEffect(() => {
    labelCache ??= api.taxonomy().then((cats) =>
      Object.fromEntries(cats.flatMap((c) => c.attributes.map((a) => [a.name, a]))),
    ).catch(() => {
      labelCache = null;
      return {};
    });
    labelCache.then(setSpecs);
  }, []);
  return (name: string) => specs[name]?.label ?? name.replaceAll("_", " ");
}

export function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("");
}


// ---------- controles ----------
export function useDebounced<T>(value: T, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export function SearchInput({ value, onChange, placeholder, id = "q" }: {
  value: string; onChange: (v: string) => void; placeholder: string; id?: string;
}) {
  return (
    <div className="search">
      <Icon name="search" size={16} />
      <input id={id} type="search" placeholder={placeholder} value={value} onChange={(e) => onChange(e.target.value)}
        aria-label={placeholder} />
    </div>
  );
}

export function Pagination({ page, pages, total, pageSize, onPage, onPageSize, noun = "productos" }: {
  page: number; pages: number; total: number; pageSize: number; onPage: (p: number) => void;
  onPageSize?: (n: number) => void; noun?: string;
}) {
  if (!total) return null;
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  const nums: (number | "…")[] = [];
  for (let i = 1; i <= pages; i++) {
    if (i === 1 || i === pages || Math.abs(i - page) <= 1) nums.push(i);
    else if (nums.at(-1) !== "…") nums.push("…");
  }
  return (
    <div className="pager">
      <span className="muted">{from}–{to} de {total} {noun}</span>
      <div className="pager-right">
        {onPageSize && (
          <label className="pager-size">
            <span className="muted">Por página</span>
            <select value={pageSize} onChange={(e) => onPageSize(Number(e.target.value))}>
              {[10, 20, 50].map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
        )}
        <nav className="pager-pages" aria-label="Paginación">
          <button type="button" className="pg" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Anterior">
            <Icon name="left" size={16} />
          </button>
          {nums.map((n, i) => n === "…"
            ? <span key={`e${i}`} className="pg-gap">…</span>
            : <button type="button" key={n} className="pg" aria-current={n === page ? "page" : undefined} onClick={() => onPage(n)}>{n}</button>)}
          <button type="button" className="pg" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Siguiente">
            <Icon name="right" size={16} />
          </button>
        </nav>
      </div>
    </div>
  );
}

export function Toggle({ checked, onChange, disabled, label }: {
  checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string;
}) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled}
      className={`switch${checked ? " on" : ""}`} onClick={() => onChange(!checked)}>
      <span />
    </button>
  );
}

export function Progress({ done, total }: { done: number; total: number }) {
  const pct = total ? Math.round((done / total) * 100) : 0;
  return (
    <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
      <span style={{ width: `${pct}%` }} />
    </div>
  );
}

export function Modal({ title, onClose, children, footer, wide }: {
  title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    ref.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal${wide ? " modal-wide" : ""}`} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={ref}>
        <div className="modal-head">
          <h2>{title}</h2>
          <button type="button" className="ghost-btn" onClick={onClose} aria-label="Cerrar"><Icon name="x" /></button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function formatDateTime(iso?: string | null) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString("es", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function formatSize(bytes?: number) {
  if (!bytes) return "";
  return bytes > 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

export function usd(v?: number) {
  if (v === undefined || v === null) return "—";
  if (v === 0) return "USD 0";
  return v < 0.01 ? `USD ${v.toFixed(4)}` : `USD ${v.toFixed(2)}`;
}

/** Nombre legible de cada motivo de revisión. */
export const REASON_LABEL: Record<string, string> = {
  FALTANTE_OBLIGATORIO: "Falta un dato obligatorio", CONFLICTO_NO_RESUELTO: "Conflicto entre fuentes",
  VOLTAJE_INCOMPATIBLE: "Voltaje fuera del mercado", TITULO_ENGANOSO: "Título engañoso",
  CATEGORIA_INCIERTA: "Categoría incierta", CONTENIDO_NO_VERIFICADO: "Contenido no verificado",
  EVIDENCIA_INVALIDA: "Citas descartadas", AMBIGUEDAD: "Ambigüedad",
  PROVEEDOR_EN_OBSERVACION: "Proveedor en observación", REGLA_PERSONALIZADA: "Regla de contenido",
  UNIDAD_SIN_CONVERSION: "Unidad sin conversión",
};

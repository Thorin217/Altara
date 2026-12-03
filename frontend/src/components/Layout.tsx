import { useState } from "react";
import { Link, NavLink, Outlet, useMatches, useNavigate } from "react-router-dom";
import { useAuth } from "./auth";
import { RunsProvider, useRuns } from "./runs";
import { Icon, LogoMark, Progress, initials } from "./ui";

type Handle = { title?: string };

export default function Layout() {
  return <RunsProvider><Shell /></RunsProvider>;
}

function RunStatus() {
  const { active } = useRuns();
  if (!active) return <span className="muted">Arcadia Retail</span>;
  return (
    <Link to="/cargas" className="run-chip" title="Ver el procesamiento">
      <span className="spinner" aria-hidden="true" />
      <span>
        {active.state === "queued" ? "En cola…" : `Procesando ${active.current || ""}`}
        <small>{active.done} de {active.total || "…"}</small>
      </span>
      <Progress done={active.done} total={active.total} />
    </Link>
  );
}

function FinishedBanner() {
  const { finished, dismiss } = useRuns();
  if (!finished) return null;
  const s = finished.summary;
  const failed = finished.state === "failed";
  return (
    <div className={`banner ${failed ? "banner-error" : "banner-ok"}`} role="status">
      <Icon name={failed ? "alert" : "check"} size={18} />
      <span>
        {failed
          ? <><b>No se pudo procesar el paquete.</b> {finished.error}</>
          : <><b>Procesamiento terminado.</b> {s.approved} aprobados · {s.review} esperan revisión.</>}
      </span>
      {!failed && <Link to="/bandeja" onClick={dismiss}>Ir a la bandeja</Link>}
      <button type="button" className="ghost-btn" aria-label="Cerrar aviso" onClick={dismiss}><Icon name="x" size={16} /></button>
    </div>
  );
}

function Shell() {
  const { openUpload } = useRuns();
  const matches = useMatches();
  const title = (matches.at(-1)?.handle as Handle | undefined)?.title ?? "Altara";
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("altara.sidebar") === "collapsed");
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  function toggle() {
    setCollapsed((c) => {
      localStorage.setItem("altara.sidebar", c ? "open" : "collapsed");
      return !c;
    });
  }

  async function signOut() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className={`shell${collapsed ? " collapsed" : ""}`}>
      <aside className="sidebar">
        <Link to="/" className="brand" aria-label="Altara by Siman, inicio">
          <LogoMark />
          <div>
            <div className="brand-word">altara</div>
            <div className="brand-by">by <b>Siman</b></div>
          </div>
        </Link>
        <div className="side-actions">
          <button type="button" className="btn btn-brand" title="Cargar paquete" onClick={openUpload}>
            <Icon name="upload" size={18} /><span>Cargar paquete</span>
          </button>
          <Link to="/bandeja" className="icon-btn" aria-label="Bandeja de revisión" title="Pendientes">
            <Icon name="inbox" />
          </Link>
        </div>
        <nav className="nav" aria-label="Principal">
          <NavLink to="/" end title="Panel"><Icon name="home" /><span>Panel</span></NavLink>
          <NavLink to="/bandeja" title="Bandeja de revisión"><Icon name="list" /><span>Bandeja de revisión</span></NavLink>
          <NavLink to="/calidad" title="Calidad y costo"><Icon name="chart" /><span>Calidad y costo</span></NavLink>
          <NavLink to="/cargas" title="Cargas"><Icon name="upload" /><span>Cargas</span></NavLink>
          <NavLink to="/proveedores" title="Proveedores"><Icon name="truck" /><span>Proveedores</span></NavLink>
        </nav>
        <div className="nav-title">Catálogo</div>
        <nav className="nav" aria-label="Catálogo">
          <NavLink to="/catalogo/productos" title="Productos"><Icon name="folder" /><span>Productos</span></NavLink>
          <NavLink to="/catalogo/taxonomia" title="Taxonomía"><Icon name="tag" /><span>Taxonomía</span></NavLink>
          <NavLink to="/catalogo/reglas" title="Reglas de contenido"><Icon name="doc" /><span>Reglas de contenido</span></NavLink>
        </nav>
        <div className="nav nav-bottom">
          {user && (
            <div className="user-card">
              <span className="avatar" aria-hidden="true">{initials(user.name)}</span>
              <div className="who">
                <div style={{ fontWeight: 600 }}>{user.name}</div>
                <div className="muted" style={{ fontSize: 13 }}>{user.email}</div>
              </div>
            </div>
          )}
          <a href="#" onClick={(e) => { e.preventDefault(); signOut(); }} title="Cerrar sesión">
            <Icon name="logout" /><span>Cerrar sesión</span>
          </a>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="topbar-left">
            <button type="button" className="ghost-btn" aria-label="Mostrar u ocultar el menú" onClick={toggle}>
              <Icon name="sidebar" size={22} />
            </button>
            <span className="divider-v" aria-hidden="true" />
            <span className="topbar-title">{title}</span>
          </div>
          <RunStatus />
        </header>
        <main className="content">
          <FinishedBanner />
          <Outlet />
        </main>
      </div>
    </div>
  );
}

import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../components/auth";
import { LogoMark } from "../components/ui";

export default function Login() {
  const { user, ready, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [forgot, setForgot] = useState(false);

  if (ready && user) return <Navigate to={from} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!email.trim() || !password) {
      setError("Escribe tu correo y tu contraseña.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await login(email, password, remember);
      navigate(from, { replace: true });
    } catch (err) {
      setError((err as Error).message || "No se pudo iniciar sesión.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <div className="login-form-side">
        <form className="login-form" onSubmit={submit} noValidate>
          <div className="login-brand">
            <LogoMark size={48} />
            <div>
              <div className="brand-word">altara</div>
              <div className="brand-by">by <b>Siman</b></div>
            </div>
          </div>
          <div>
            <h1>Inicia sesión</h1>
            <p className="muted" style={{ margin: "6px 0 0" }}>Usa tu cuenta de Arcadia Retail para revisar productos.</p>
          </div>
          <div>
            <label className="lbl" htmlFor="correo">Correo</label>
            <input id="correo" type="email" autoComplete="username" placeholder="nombre@empresa.com" required
              value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div>
            <label className="lbl" htmlFor="clave">Contraseña</label>
            <input id="clave" type="password" autoComplete="current-password" placeholder="Tu contraseña" required
              value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          <div className="login-row">
            <label><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />Recordarme</label>
            <button type="button" className="link-btn" onClick={() => setForgot((f) => !f)}>¿Olvidaste tu contraseña?</button>
          </div>
          {forgot && <div className="hint" role="status">Pide a tu administrador de Altara que restablezca tu contraseña.</div>}
          {error && <div className="error" role="alert">{error}</div>}
          <button type="submit" className="btn btn-brand btn-login" disabled={busy}>
            {busy ? "Ingresando…" : "Ingresar"}
          </button>
        </form>
      </div>
      <div className="login-art">
        <svg className="mark" aria-hidden="true" width="520" height="520" viewBox="0 0 120 120">
          <path d="M12 112 L60 8 L108 112" fill="none" stroke="#FFFFFF" strokeWidth="16" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M38 74 L54 90 L86 54" fill="none" stroke="#FFFFFF" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <h2>Datos listos para publicar.</h2>
        <p>Altara revisa, normaliza y completa la ficha de cada producto. Lo que no cuadra pasa a una persona, con su motivo y su fuente.</p>
      </div>
    </div>
  );
}

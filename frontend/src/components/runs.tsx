import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api/client";
import type { Run } from "../api/types";
import UploadDialog from "./UploadDialog";

interface RunsCtx {
  active: Run | null;
  /** Último procesamiento terminado en esta sesión (para avisar y refrescar). */
  finished: Run | null;
  /** Cambia cada vez que termina un procesamiento: úsalo como dependencia para recargar datos. */
  version: number;
  llm: { available: boolean; model: string | null };
  start: (packageId: number | undefined, mode: "llm" | "no-llm", keepDecisions?: boolean) => Promise<Run>;
  openUpload: () => void;
  dismiss: () => void;
}

const Ctx = createContext<RunsCtx | null>(null);

export function RunsProvider({ children }: { children: ReactNode }) {
  const [active, setActive] = useState<Run | null>(null);
  const [finished, setFinished] = useState<Run | null>(null);
  const [version, setVersion] = useState(0);
  const [llm, setLlm] = useState<{ available: boolean; model: string | null }>({ available: false, model: null });
  const [uploading, setUploading] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const poll = useCallback(async (id: number) => {
    try {
      const run = await api.run(id);
      if (run.state === "done" || run.state === "failed") {
        setActive(null);
        setFinished(run);
        setVersion((v) => v + 1);
        return;
      }
      setActive(run);
    } catch {
      /* error de red pasajero: se reintenta */
    }
    timer.current = setTimeout(() => poll(id), 1000);
  }, []);

  useEffect(() => {
    api.settings().then((s) => setLlm({ available: s.llm_available, model: s.llm_model })).catch(() => {});
    api.activeRun().then((r) => {
      if (r) {
        setActive(r);
        poll(r.id);
      }
    }).catch(() => {});
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [poll]);

  const start = useCallback(async (packageId: number | undefined, mode: "llm" | "no-llm", keepDecisions = false) => {
    const run = await api.startRun({ package_id: packageId, mode, keep_decisions: keepDecisions });
    setFinished(null);
    setActive(run);
    if (timer.current) clearTimeout(timer.current);
    poll(run.id);
    return run;
  }, [poll]);

  const value: RunsCtx = {
    active, finished, version, llm, start,
    openUpload: () => setUploading(true),
    dismiss: () => setFinished(null),
  };

  return (
    <Ctx.Provider value={value}>
      {children}
      {uploading && <UploadDialog onClose={() => setUploading(false)} />}
    </Ctx.Provider>
  );
}

export function useRuns() {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useRuns fuera de RunsProvider");
  return ctx;
}

import { useEffect, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "./AuthContext";

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { status, ensureSession } = useAuth();
  const location = useLocation();

  useEffect(() => {
    if (status === "unknown") {
      void ensureSession();
    }
  }, [status, ensureSession]);

  if (status === "unknown" || status === "loading") {
    return (
      <section
        aria-busy="true"
        className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-600"
      >
        Checking your session…
      </section>
    );
  }

  if (status === "unauthenticated") {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return <>{children}</>;
}

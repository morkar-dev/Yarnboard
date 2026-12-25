/** Redirects to /login if there's no logged-in user once the initial
 * session-restore check (AuthContext's `loading`) has finished. */
import type { ReactNode } from "react";
import { Spinner } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import { Navigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export default function ProtectedRoute({ children }: { children: ReactNode }) {
  const { user, loading, unreachable } = useAuth();
  const { t } = useTranslation();

  if (loading) {
    return (
      <div className="mt-4" role="status">
        <Spinner animation="border" variant="primary" />
        {unreachable && <p className="text-muted mt-3">{t("auth.unreachable")}</p>}
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

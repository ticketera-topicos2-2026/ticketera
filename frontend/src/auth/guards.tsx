import { useEffect, type ReactNode } from "react";
import { useLocation } from "react-router";

import { AccessDeniedPage } from "@/pages/AccessDeniedPage";

import { useAuth } from "./AuthProvider";
import type { PlatformRole } from "./types";

function Waiting({ text }: { text: string }) {
  return (
    <p role="status" className="py-16 text-center text-muted-foreground">
      {text}
    </p>
  );
}

/**
 * Renders the page only with a session; an anonymous user is sent to sign in and comes back to this page. Nothing
 * inside renders, so no protected API call is made (Req: Pages are guarded by session).
 */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { session, ready, signIn, signingOut } = useAuth();
  const location = useLocation();
  const returnTo = location.pathname + location.search;

  useEffect(() => {
    if (ready && !session && !signingOut) {
      void signIn(returnTo);
    }
  }, [ready, session, signingOut, returnTo, signIn]);

  if (signingOut) {
    return <Waiting text="Cerrando sesión…" />;
  }
  if (!session) {
    return <Waiting text={ready ? "Redirigiendo al inicio de sesión…" : "Cargando…"} />;
  }
  return children;
}

/**
 * Like RequireAuth, and a signed-in user without the role sees the access-denied page in place (Req: Pages are
 * guarded by role). It only shapes the interface: each service checks the role again (403).
 */
export function RequireRole({ role, children }: { role: PlatformRole | PlatformRole[]; children: ReactNode }) {
  const { session } = useAuth();
  const allowed = Array.isArray(role) ? role : [role];
  return (
    <RequireAuth>
      {session && !session.roles.some((owned) => allowed.includes(owned)) ? <AccessDeniedPage /> : children}
    </RequireAuth>
  );
}

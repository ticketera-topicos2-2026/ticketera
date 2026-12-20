import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";

import { useAuth } from "@/auth/AuthProvider";
import { safeReturnTo } from "@/auth/roles";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";

/**
 * /signin-callback (IA-13): exchanges the code for the tokens and goes back to the page that started the sign-in.
 * The address loses `code` and `state` in both outcomes, so a reload never sends them again.
 */
export function SignInCallbackPage() {
  const { completeSignIn, signIn } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [failed, setFailed] = useState(false);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) {
      return;
    }
    started.current = true;
    const url = `${window.location.origin}${location.pathname}${location.search}`;
    completeSignIn(url)
      .then((returnTo) => {
        void navigate(safeReturnTo(returnTo), { replace: true });
      })
      .catch(() => {
        setFailed(true);
        void navigate("/signin-callback", { replace: true });
      });
  }, [completeSignIn, location.pathname, location.search, navigate]);

  if (!failed) {
    return (
      <p role="status" className="py-16 text-center text-muted-foreground">
        Iniciando sesión…
      </p>
    );
  }
  return (
    <div className="mx-auto my-12 flex max-w-lg flex-col gap-4">
      <Alert variant="destructive">
        <AlertTitle>No se pudo iniciar sesión</AlertTitle>
        <AlertDescription>Se canceló el inicio de sesión o el enlace ya no es válido.</AlertDescription>
      </Alert>
      <Button className="self-start" onClick={() => void signIn("/")}>
        Intentar de nuevo
      </Button>
    </div>
  );
}

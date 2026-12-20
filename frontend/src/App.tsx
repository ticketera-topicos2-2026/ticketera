import { Link, Route, Routes } from "react-router";

import { AuthProvider } from "@/auth/AuthProvider";
import { RequireAuth } from "@/auth/guards";
import type { AuthClient } from "@/auth/types";
import { Layout } from "@/layout/Layout";
import { AccountPage } from "@/pages/AccountPage";
import { SignInCallbackPage } from "@/pages/SignInCallbackPage";
import StatusPage from "@/pages/StatusPage";

export interface AppProps {
  /** Public address of the gateway, for example http://localhost:18080 (VITE_API_BASE_URL). */
  apiBaseUrl: string;
  authClient: AuthClient;
}

function NotFoundPage() {
  return (
    <section className="py-16 text-center">
      <h1 className="font-heading text-3xl font-bold">Página no encontrada</h1>
      <Link className="mt-4 inline-block text-primary underline" to="/events">
        Ver los eventos
      </Link>
    </section>
  );
}

/** The routes of GoPass (IA-13): React Router in declarative mode, inside the BrowserRouter of main.tsx. */
export default function App({ apiBaseUrl, authClient }: AppProps) {
  return (
    <AuthProvider client={authClient} apiBaseUrl={apiBaseUrl}>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<StatusPage apiBaseUrl={apiBaseUrl} />} />
          <Route
            path="/account"
            element={
              <RequireAuth>
                <AccountPage />
              </RequireAuth>
            }
          />
          <Route path="/signin-callback" element={<SignInCallbackPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </AuthProvider>
  );
}

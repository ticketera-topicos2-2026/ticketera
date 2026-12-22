import { Link, Route, Routes } from "react-router";

import { AuthProvider } from "@/auth/AuthProvider";
import { RequireAuth, RequireRole } from "@/auth/guards";
import type { AuthClient, PlatformRole } from "@/auth/types";
import { Layout } from "@/layout/Layout";
import { AccountPage } from "@/pages/AccountPage";
import { EventDetailPage } from "@/pages/catalog/EventDetailPage";
import { EventEditorPage } from "@/pages/catalog/EventEditorPage";
import { EventsPage } from "@/pages/catalog/EventsPage";
import { MyEventsPage } from "@/pages/catalog/MyEventsPage";
import { RecommendationsPage } from "@/pages/recommendations/RecommendationsPage";
import { BuyPage } from "@/pages/sales/BuyPage";
import { OrderPage } from "@/pages/sales/OrderPage";
import { OrdersPage } from "@/pages/sales/OrdersPage";
import { SignInCallbackPage } from "@/pages/SignInCallbackPage";
import StatusPage from "@/pages/StatusPage";

export interface AppProps {
  /** Public address of the gateway, for example http://localhost:18080 (VITE_API_BASE_URL). */
  apiBaseUrl: string;
  authClient: AuthClient;
}

/** Who manages events: an EVENT_OWNER their own, an ADMIN all of them. */
const MANAGERS: PlatformRole[] = ["EVENT_OWNER", "ADMIN"];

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
          <Route path="/events" element={<EventsPage />} />
          <Route path="/events/:eventId" element={<EventDetailPage />} />
          <Route
            path="/events/:eventId/buy"
            element={
              <RequireRole role="CLIENT">
                <BuyPage />
              </RequireRole>
            }
          />
          <Route
            path="/orders"
            element={
              <RequireRole role="CLIENT">
                <OrdersPage />
              </RequireRole>
            }
          />
          <Route
            path="/orders/:orderId"
            element={
              <RequireRole role="CLIENT">
                <OrderPage />
              </RequireRole>
            }
          />
          <Route
            path="/recommendations"
            element={
              <RequireRole role="CLIENT">
                <RecommendationsPage />
              </RequireRole>
            }
          />
          <Route
            path="/manage/events"
            element={
              <RequireRole role={MANAGERS}>
                <MyEventsPage />
              </RequireRole>
            }
          />
          <Route
            path="/manage/events/new"
            element={
              <RequireRole role={MANAGERS}>
                <EventEditorPage />
              </RequireRole>
            }
          />
          <Route
            path="/manage/events/:eventId"
            element={
              <RequireRole role={MANAGERS}>
                <EventEditorPage />
              </RequireRole>
            }
          />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </AuthProvider>
  );
}

import { UserManager } from "oidc-client-ts";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

// Typography of the GoPass identity (D-38), served from the project (no external font CDN).
import "@fontsource/plus-jakarta-sans/600.css";
import "@fontsource/plus-jakarta-sans/700.css";
import "@fontsource/plus-jakarta-sans/800.css";
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "./styles.css";

import App from "./App";
import { OidcAuthClient, oidcSettings } from "./auth/oidcAuthClient";

function required(name: string, value: string | undefined): string {
  if (!value) {
    throw new Error(`Missing ${name}: set by Compose (docker-compose.yml, service frontend)`);
  }
  return value;
}

// Public address of the gateway, set by Compose from GATEWAY_PORT (DS-15).
const apiBaseUrl = required("VITE_API_BASE_URL", import.meta.env.VITE_API_BASE_URL);
const settings = oidcSettings(
  required("VITE_OIDC_AUTHORITY", import.meta.env.VITE_OIDC_AUTHORITY),
  required("VITE_OIDC_CLIENT_ID", import.meta.env.VITE_OIDC_CLIENT_ID),
  window.location.origin,
);

if (window.location.pathname === "/silent-callback") {
  // The hidden frame of a silent sign-in (IA-14): it hands the answer to the page that opened it and renders nothing,
  // so it never starts a silent sign-in of its own.
  void new UserManager(settings).signinSilentCallback();
} else {
  const root = document.getElementById("root");
  if (!root) {
    throw new Error("Missing #root element in index.html");
  }
  const authClient = new OidcAuthClient(new UserManager(settings));
  createRoot(root).render(
    <StrictMode>
      <BrowserRouter>
        <App apiBaseUrl={apiBaseUrl} authClient={authClient} />
      </BrowserRouter>
    </StrictMode>,
  );
}

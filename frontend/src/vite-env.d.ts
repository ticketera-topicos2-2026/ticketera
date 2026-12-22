/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Public address of the gateway, for example http://localhost:18080. */
  readonly VITE_API_BASE_URL?: string;
  /** The ticketera realm through the gateway, for example http://localhost:18080/auth/realms/ticketera (IA-13). */
  readonly VITE_OIDC_AUTHORITY?: string;
  /** The frontend client of the realm: ticketera-frontend. */
  readonly VITE_OIDC_CLIENT_ID?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

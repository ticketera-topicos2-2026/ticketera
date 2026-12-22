import { PLATFORM_ROLES, type PlatformRole } from "./types";

/**
 * The platform roles of the ID token's `realm_access.roles`, in a fixed order. Default roles such as
 * `offline_access` are dropped. The frontend never decodes the access token; services enforce the roles.
 */
export function platformRoles(claims: { realm_access?: { roles?: unknown } }): PlatformRole[] {
  const roles = claims.realm_access?.roles;
  if (!Array.isArray(roles)) {
    return [];
  }
  return PLATFORM_ROLES.filter((role) => roles.includes(role));
}

/** A same-origin relative path, else "/": the sign-in callback never navigates to another site. */
export function safeReturnTo(value: unknown): string {
  if (typeof value !== "string" || !value.startsWith("/") || value.startsWith("//") || value.startsWith("/\\")) {
    return "/";
  }
  return value;
}

export const ROLE_LABELS: Record<PlatformRole, string> = {
  ADMIN: "Administrador",
  EVENT_OWNER: "Organizador",
  CLIENT: "Cliente",
};

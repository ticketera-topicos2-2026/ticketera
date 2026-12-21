/** Spanish (Argentina) labels and formats of the screens. */
import type { EventType, ZoneModality } from "@/api/types";

/** Events happen in Argentina, UTC-3 all year. */
export const EVENT_TIME_ZONE = "America/Argentina/Buenos_Aires";
const OFFSET = "-03:00";

export const EVENT_TYPE_LABELS: Record<EventType, string> = {
  CONCERT: "Concierto",
  THEATER: "Teatro",
  SPORTS: "Deporte",
  CONFERENCE: "Conferencia",
  FESTIVAL: "Festival",
  OTHER: "Otro",
};

export const MODALITY_LABELS: Record<ZoneModality, string> = {
  NUMBERED: "Numerada",
  UNNUMBERED: "No numerada",
};

export const ORDER_STATUS_LABELS: Record<string, string> = {
  CONFIRMED: "Confirmada",
  PENDING: "Pendiente",
  CANCELLED: "Cancelada",
};

const dateFormat = new Intl.DateTimeFormat("es-AR", {
  timeZone: EVENT_TIME_ZONE,
  weekday: "short",
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

const dayMonthFormat = new Intl.DateTimeFormat("es-AR", { timeZone: EVENT_TIME_ZONE, day: "numeric", month: "short" });

/** The short date of a cover, for example "15 nov". */
export function formatDayMonth(iso: string): string {
  return dayMonthFormat.format(new Date(iso)).replace(".", "");
}

const moneyFormat = new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS" });

export function formatDate(iso: string): string {
  return dateFormat.format(new Date(iso));
}

/** Prices travel in centavos (integers); for example 1500000 is $ 15.000,00. */
export function formatArs(centavos: number): string {
  return moneyFormat.format(centavos / 100);
}

/** "2027-01-09T20:00" in Argentina → "2027-01-09T20:00:00-03:00". */
export function localToIso(local: string): string {
  return `${local}:00${OFFSET}`;
}

/** An aware date → "YYYY-MM-DDTHH:mm" in Argentina, for a datetime-local input. */
export function isoToLocal(iso: string): string {
  return new Date(Date.parse(iso) - 3 * 60 * 60 * 1000).toISOString().slice(0, 16);
}

/** "2027-01" → the first instant of that month and of the next one, in Argentina. */
export function monthRange(month: string): { from: string; to: string } | null {
  const match = /^(\d{4})-(\d{2})$/.exec(month);
  if (!match) {
    return null;
  }
  const year = Number(match[1]);
  const monthNumber = Number(match[2]);
  if (monthNumber < 1 || monthNumber > 12) {
    return null;
  }
  const next = monthNumber === 12 ? `${year + 1}-01` : `${year}-${String(monthNumber + 1).padStart(2, "0")}`;
  return { from: `${month}-01T00:00:00${OFFSET}`, to: `${next}-01T00:00:00${OFFSET}` };
}

export function plural(count: number, singular: string, pluralForm: string): string {
  return `${count} ${count === 1 ? singular : pluralForm}`;
}

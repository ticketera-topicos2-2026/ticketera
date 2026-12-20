import { CalendarDays, MapPin } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link } from "react-router";

import { useAuth } from "@/auth/AuthProvider";
import { publicFetch, readJson } from "@/api/http";
import { EVENT_TYPES, type EventType, type Page, type PublicEvent } from "@/api/types";
import { useResource } from "@/api/useResource";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label, Select } from "@/components/ui/input";
import { eventImage } from "@/lib/eventImages";
import { EVENT_TYPE_LABELS, MODALITY_LABELS, formatDate, monthRange, plural } from "@/lib/format";

const PAGE_SIZE = 6;

interface Filters {
  type: EventType | "";
  month: string;
  offset: number;
}

function catalogQuery({ type, month, offset }: Filters): string {
  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
  if (type) params.set("type", type);
  const range = monthRange(month);
  if (range) {
    params.set("starts_from", range.from);
    params.set("starts_to", range.to);
  }
  return `/api/catalog/events?${params.toString()}`;
}

/** A card of the catalog (mockup catalog/01): cover, type, date, venue and zones. */
export function EventCard({ event }: { event: PublicEvent }) {
  return (
    <article className="flex flex-col overflow-hidden rounded-card border border-border bg-card shadow-card">
      <div className="bg-brand relative aspect-video">
        <img
          src={eventImage(event.type, event.id)}
          alt=""
          loading="lazy"
          className="absolute inset-0 size-full object-cover"
        />
        <div className="absolute inset-0 bg-gradient-to-t from-black/45 to-transparent" />
        <Badge className="absolute left-3 top-3 bg-white/90">{EVENT_TYPE_LABELS[event.type]}</Badge>
      </div>
      <div className="flex flex-1 flex-col gap-2 p-4">
        <h2 className="font-heading text-lg font-bold leading-tight">
          <Link to={`/events/${event.id}`} className="hover:text-primary">
            {event.title}
          </Link>
        </h2>
        <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
          <CalendarDays className="size-4" aria-hidden="true" />
          {formatDate(event.starts_at)}
        </p>
        <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
          <MapPin className="size-4" aria-hidden="true" />
          {event.venue.name} · {event.venue.city}
        </p>
        <ul className="mt-auto flex flex-wrap gap-1.5 pt-2" aria-label="Zonas">
          {event.zones.map((zone) => (
            <li key={zone.code}>
              <Badge variant="muted">
                {MODALITY_LABELS[zone.modality]} · {zone.name}
              </Badge>
            </li>
          ))}
        </ul>
      </div>
    </article>
  );
}

/** The public catalog /events (Req: Anyone browses the published upcoming events). */
export function EventsPage() {
  const { apiBaseUrl } = useAuth();
  const [draft, setDraft] = useState<Filters>({ type: "", month: "", offset: 0 });
  const [filters, setFilters] = useState<Filters>(draft);
  const path = catalogQuery(filters);
  const events = useResource(path, (signal) =>
    publicFetch(apiBaseUrl, path, { signal }).then((response) => readJson<Page<PublicEvent>>(response)),
  );

  const applyFilters = (submitted: FormEvent) => {
    submitted.preventDefault();
    setFilters({ ...draft, offset: 0 });
  };
  const goTo = (offset: number) => setFilters((current) => ({ ...current, offset }));
  const page = events.data;

  return (
    <section className="py-8">
      <h1 className="font-heading text-3xl font-extrabold">Eventos</h1>
      <p className="mt-1 text-muted-foreground">Encontrá tu próximo show, obra, partido o festival.</p>

      <form onSubmit={applyFilters} className="mt-6 flex flex-wrap items-end gap-4 rounded-card bg-card p-4 shadow-card">
        <div className="flex min-w-44 flex-col gap-1.5">
          <Label htmlFor="filter-type">Tipo</Label>
          <Select
            id="filter-type"
            value={draft.type}
            onChange={(changed) => setDraft({ ...draft, type: changed.target.value as EventType | "" })}
          >
            <option value="">Todos los tipos</option>
            {EVENT_TYPES.map((type) => (
              <option key={type} value={type}>
                {EVENT_TYPE_LABELS[type]}
              </option>
            ))}
          </Select>
        </div>
        <div className="flex min-w-44 flex-col gap-1.5">
          <Label htmlFor="filter-month">Mes</Label>
          <Input
            id="filter-month"
            type="month"
            value={draft.month}
            onChange={(changed) => setDraft({ ...draft, month: changed.target.value })}
          />
        </div>
        <Button type="submit">Filtrar</Button>
      </form>

      {events.error ? (
        <Alert variant="destructive" className="mt-6">
          No pudimos cargar el catálogo. Probá de nuevo en unos minutos.
        </Alert>
      ) : null}
      {!page && events.loading ? (
        <p role="status" className="py-12 text-center text-muted-foreground">
          Cargando eventos…
        </p>
      ) : null}

      {page ? (
        <>
          <p className="mt-6 text-sm text-muted-foreground">
            {plural(page.total, "evento publicado", "eventos publicados")}
          </p>
          {page.items.length === 0 ? (
            <p className="py-12 text-center text-muted-foreground">No hay eventos publicados con estos filtros.</p>
          ) : (
            <div className="mt-3 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {page.items.map((event) => (
                <EventCard key={event.id} event={event} />
              ))}
            </div>
          )}
          {page.total > 0 ? (
            <nav aria-label="Páginas" className="mt-6 flex items-center justify-between gap-4">
              <Button
                variant="outline"
                disabled={page.offset === 0}
                onClick={() => goTo(Math.max(0, page.offset - PAGE_SIZE))}
              >
                Anterior
              </Button>
              <span className="text-sm text-muted-foreground">
                Mostrando {page.offset + 1}–{Math.min(page.offset + page.limit, page.total)} de {page.total}
              </span>
              <Button
                variant="outline"
                disabled={page.offset + PAGE_SIZE >= page.total}
                onClick={() => goTo(page.offset + PAGE_SIZE)}
              >
                Siguiente
              </Button>
            </nav>
          ) : null}
        </>
      ) : null}
    </section>
  );
}

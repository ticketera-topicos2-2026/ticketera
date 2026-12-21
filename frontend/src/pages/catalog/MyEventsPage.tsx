import { Plus } from "lucide-react";
import { Link } from "react-router";

import { useApiFetch, useAuth } from "@/auth/AuthProvider";
import { readJson } from "@/api/http";
import type { ManagedEvent, Page } from "@/api/types";
import { useResource } from "@/api/useResource";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { eventImage } from "@/lib/eventImages";
import { formatDate } from "@/lib/format";

export function StatusBadge({ status }: { status: ManagedEvent["status"] }) {
  return status === "PUBLISHED" ? <Badge variant="success">Publicado</Badge> : <Badge variant="warning">Borrador</Badge>;
}

/** "My events" /manage/events: an EVENT_OWNER sees theirs and an ADMIN sees all, in both states. */
export function MyEventsPage() {
  const apiFetch = useApiFetch();
  const { session } = useAuth();
  const path = "/api/catalog/manage/events?limit=100&offset=0";
  const events = useResource(path, (signal) =>
    apiFetch(path, { signal }).then((response) => readJson<Page<ManagedEvent>>(response)),
  );
  const isAdmin = session?.roles.includes("ADMIN") ?? false;

  return (
    <section className="py-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="font-heading text-3xl font-extrabold tracking-tight">Mis eventos</h1>
          <p className="mt-1 text-muted-foreground">
            {isAdmin ? "Todos los eventos de la plataforma." : "Tus borradores y tus eventos publicados."}
          </p>
        </div>
        <Button asChild>
          <Link to="/manage/events/new">
            <Plus aria-hidden="true" />
            Nuevo evento
          </Link>
        </Button>
      </div>

      {events.error ? (
        <Alert variant="destructive" className="mt-6">
          No pudimos cargar tus eventos. Probá de nuevo en unos minutos.
        </Alert>
      ) : null}
      {!events.data && events.loading ? (
        <p role="status" className="py-12 text-center text-muted-foreground">
          Cargando…
        </p>
      ) : null}
      {events.data && events.data.items.length === 0 ? (
        <p className="py-12 text-center text-muted-foreground">Todavía no creaste eventos.</p>
      ) : null}

      <ul className="mt-6 flex flex-col gap-3">
        {events.data?.items.map((event) => (
          <li
            key={event.id}
            className="lift flex flex-wrap items-center justify-between gap-3 rounded-card border border-white bg-card p-4 shadow-card"
          >
            <div className="flex items-center gap-4">
              <img src={eventImage(event.type, event.id)} alt="" loading="lazy" className="size-14 rounded-xl object-cover" />
              <div className="flex flex-col gap-1">
              <span className="font-heading font-bold">{event.title}</span>
              <span className="text-sm text-muted-foreground">
                {formatDate(event.starts_at)} · {event.venue.name} · versión {event.version}
              </span>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <StatusBadge status={event.status} />
              {event.status === "DRAFT" ? (
                <Button asChild variant="outline" size="sm">
                  <Link to={`/manage/events/${event.id}`}>Editar</Link>
                </Button>
              ) : (
                <Button asChild variant="outline" size="sm">
                  <Link to={`/events/${event.id}`}>Ver en el catálogo</Link>
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

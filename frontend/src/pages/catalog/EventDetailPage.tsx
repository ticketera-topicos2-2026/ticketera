import { CalendarDays, MapPin, Ticket, Users } from "lucide-react";
import { Link, useParams } from "react-router";

import { useAuth } from "@/auth/AuthProvider";
import { publicFetch, readJson, statusOf } from "@/api/http";
import type { PublicEvent, Zone } from "@/api/types";
import { useResource } from "@/api/useResource";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { eventImage } from "@/lib/eventImages";
import { EVENT_TYPE_LABELS, MODALITY_LABELS, formatDate } from "@/lib/format";

function ZoneSection({ zone }: { zone: Zone }) {
  const headingId = `zone-${zone.code}`;
  return (
    <section aria-labelledby={headingId} className="rounded-card border border-border bg-card p-4">
      <div className="flex items-center justify-between gap-2">
        <h3 id={headingId} className="font-heading text-lg font-bold">
          {zone.name}
        </h3>
        <Badge variant={zone.modality === "NUMBERED" ? "default" : "muted"}>{MODALITY_LABELS[zone.modality]}</Badge>
      </div>
      {zone.modality === "NUMBERED" ? (
        <>
          <p className="mt-1 text-sm text-muted-foreground">{zone.seat_count} asientos con número</p>
          <ul className="mt-3 flex flex-wrap gap-1.5" aria-label={`Asientos de ${zone.name}`}>
            {(zone.seat_ids ?? []).map((seat) => (
              <li key={seat} className="rounded-sm bg-muted px-2 py-1 font-mono text-xs">
                {seat}
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="mt-1 text-sm text-muted-foreground">Capacidad: {zone.capacity} personas, sin asiento asignado</p>
      )}
    </section>
  );
}

/** The detail of a published event /events/:eventId (Req: Anyone sees a published event with its zones). */
export function EventDetailPage() {
  const { eventId = "" } = useParams();
  const { apiBaseUrl } = useAuth();
  const path = `/api/catalog/events/${encodeURIComponent(eventId)}`;
  const event = useResource(path, (signal) =>
    publicFetch(apiBaseUrl, path, { signal }).then((response) => readJson<PublicEvent>(response)),
  );

  if (event.error) {
    return statusOf(event.error) === 404 ? (
      <section className="py-16 text-center">
        <h1 className="font-heading text-3xl font-bold">Evento no encontrado</h1>
        <p className="mt-2 text-muted-foreground">No existe o todavía no se publicó.</p>
        <Link className="mt-4 inline-block text-primary underline" to="/events">
          Ver los eventos
        </Link>
      </section>
    ) : (
      <Alert variant="destructive" className="my-8">
        No pudimos cargar el evento. Probá de nuevo en unos minutos.
      </Alert>
    );
  }
  const data = event.data;
  if (!data || event.loading) {
    return (
      <p role="status" className="py-16 text-center text-muted-foreground">
        Cargando evento…
      </p>
    );
  }

  return (
    <article className="py-8">
      <div className="bg-brand relative overflow-hidden rounded-card text-white">
        <img
          src={eventImage(data.type, data.id)}
          alt=""
          className="absolute inset-0 size-full object-cover"
        />
        <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/40 to-black/10" />
        <div className="relative flex min-h-72 flex-col justify-end p-8">
          <Badge className="self-start bg-white/90">{EVENT_TYPE_LABELS[data.type]}</Badge>
          <h1 className="mt-3 font-heading text-4xl font-extrabold drop-shadow">{data.title}</h1>
          <p className="mt-2 opacity-90">Organiza {data.organizer_name}</p>
        </div>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[2fr_1fr]">
        <div className="flex flex-col gap-6">
          <p className="whitespace-pre-line">{data.description}</p>
          <h2 className="font-heading text-xl font-bold">Zonas</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {data.zones.map((zone) => (
              <ZoneSection key={zone.code} zone={zone} />
            ))}
          </div>
        </div>
        <aside className="flex flex-col gap-4 rounded-card bg-card p-5 shadow-card">
          <p className="flex items-center gap-2">
            <CalendarDays className="size-5 text-primary" aria-hidden="true" />
            {formatDate(data.starts_at)}
          </p>
          <p className="flex items-start gap-2">
            <MapPin className="mt-0.5 size-5 text-primary" aria-hidden="true" />
            <span>
              {data.venue.name} · {data.venue.city}
              {data.venue.address ? <span className="block text-sm text-muted-foreground">{data.venue.address}</span> : null}
            </span>
          </p>
          {data.participants.length > 0 ? (
            <div className="flex items-start gap-2">
              <Users className="mt-0.5 size-5 text-primary" aria-hidden="true" />
              <ul>
                {data.participants.map((participant) => (
                  <li key={participant.name}>{participant.name}</li>
                ))}
              </ul>
            </div>
          ) : null}
          <Button asChild size="lg">
            <Link to={`/events/${data.id}/buy`}>
              <Ticket aria-hidden="true" />
              Elegir asientos
            </Link>
          </Button>
        </aside>
      </div>
    </article>
  );
}

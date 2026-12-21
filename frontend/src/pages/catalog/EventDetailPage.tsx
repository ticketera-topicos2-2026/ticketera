import { ArrowLeft, CalendarDays, MapPin, Ticket, Users } from "lucide-react";
import { Link, useParams } from "react-router";

import { useAuth } from "@/auth/AuthProvider";
import { publicFetch, readJson, statusOf } from "@/api/http";
import type { PublicEvent, Zone } from "@/api/types";
import { useResource } from "@/api/useResource";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { eventImage } from "@/lib/eventImages";
import { EVENT_TYPE_LABELS, MODALITY_LABELS, formatDate, formatDayMonth } from "@/lib/format";

function ZoneSection({ zone }: { zone: Zone }) {
  const headingId = `zone-${zone.code}`;
  return (
    <section aria-labelledby={headingId} className="rounded-card border border-white bg-card p-5 shadow-card">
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
              <li key={seat} className="rounded-lg bg-muted px-2 py-1 font-mono text-xs">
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
      <Link to="/events" className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
        <ArrowLeft className="size-4" aria-hidden="true" />
        Todos los eventos
      </Link>
      <div className="bg-brand relative mt-3 overflow-hidden rounded-[28px] text-white shadow-[0_30px_60px_-30px_rgb(37_99_235/60%)]">
        <img src={eventImage(data.type, data.id)} alt="" className="absolute inset-0 size-full object-cover" />
        <div className="absolute inset-0 bg-gradient-to-t from-[#111827]/90 via-[#111827]/40 to-transparent" />
        <div className="relative flex min-h-96 flex-col justify-end gap-3 p-8 md:p-10">
          <div className="flex flex-wrap gap-2">
            <Badge className="glass text-foreground">{EVENT_TYPE_LABELS[data.type]}</Badge>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white px-3 py-0.5 text-xs font-semibold text-foreground">
              <CalendarDays className="size-3.5 text-primary" aria-hidden="true" />
              {formatDayMonth(data.starts_at)}
            </span>
          </div>
          <h1 className="max-w-3xl font-heading text-4xl font-extrabold leading-tight tracking-tight drop-shadow md:text-5xl">
            {data.title}
          </h1>
          <p className="flex items-center gap-1.5 opacity-90">
            <MapPin className="size-4" aria-hidden="true" />
            {data.venue.name} · {data.venue.city} · Organiza {data.organizer_name}
          </p>
        </div>
      </div>

      <div className="mt-8 grid gap-8 lg:grid-cols-[2fr_1fr]">
        <div className="flex flex-col gap-6">
          <div>
            <h2 className="font-heading text-xl font-bold">Sobre el evento</h2>
            <p className="mt-2 whitespace-pre-line leading-relaxed text-foreground/80">{data.description}</p>
          </div>
          <h2 className="font-heading text-xl font-bold">Zonas</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {data.zones.map((zone) => (
              <ZoneSection key={zone.code} zone={zone} />
            ))}
          </div>
        </div>
        <aside className="flex h-fit flex-col gap-4 rounded-card border border-white bg-card p-6 shadow-card lg:sticky lg:top-24">
          <p className="flex items-center gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent">
              <CalendarDays className="size-5 text-secondary" aria-hidden="true" />
            </span>
            {formatDate(data.starts_at)}
          </p>
          <p className="flex items-start gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent">
              <MapPin className="size-5 text-secondary" aria-hidden="true" />
            </span>
            <span>
              {data.venue.name} · {data.venue.city}
              {data.venue.address ? <span className="block text-sm text-muted-foreground">{data.venue.address}</span> : null}
            </span>
          </p>
          {data.participants.length > 0 ? (
            <div className="flex items-start gap-3">
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent">
                <Users className="size-5 text-secondary" aria-hidden="true" />
              </span>
              <ul className="pt-2">
                {data.participants.map((participant) => (
                  <li key={participant.name}>{participant.name}</li>
                ))}
              </ul>
            </div>
          ) : null}
          <Button asChild size="lg" className="mt-2">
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

import { Plus, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { useApiFetch } from "@/auth/AuthProvider";
import { newIdempotencyKey, readJson, statusOf } from "@/api/http";
import { EVENT_TYPES, type EventInput, type EventType, type ManagedEvent, type ZoneModality } from "@/api/types";
import { useResource } from "@/api/useResource";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { EVENT_TYPE_LABELS, MODALITY_LABELS, isoToLocal, localToIso } from "@/lib/format";
import { StatusBadge } from "@/pages/catalog/MyEventsPage";

interface ZoneFields {
  code: string;
  name: string;
  modality: ZoneModality;
  amount: string;
}

interface EventFields {
  title: string;
  description: string;
  type: EventType;
  organizer: string;
  startsAt: string;
  participants: string;
  venueName: string;
  venueCity: string;
  venueAddress: string;
  zones: ZoneFields[];
}

const ZONE_CODE = /^[A-Z0-9]{1,8}$/;
const STALE_MESSAGE =
  "Este borrador cambió desde que lo abriste, o ya se publicó. Recargá la página para ver la versión actual.";

function fieldsOf(event: ManagedEvent | null): EventFields {
  return {
    title: event?.title ?? "",
    description: event?.description ?? "",
    type: event?.type ?? "CONCERT",
    organizer: event?.organizer_name ?? "",
    startsAt: event ? isoToLocal(event.starts_at) : "",
    participants: event?.participants.map((participant) => participant.name).join("\n") ?? "",
    venueName: event?.venue.name ?? "",
    venueCity: event?.venue.city ?? "",
    venueAddress: event?.venue.address ?? "",
    zones:
      event?.zones.map((zone) => ({
        code: zone.code,
        name: zone.name,
        modality: zone.modality,
        amount: String((zone.modality === "NUMBERED" ? zone.seat_count : zone.capacity) ?? ""),
      })) ?? [],
  };
}

/** The problems of the form, in the order of the fields; empty when it can be sent. */
function validate(fields: EventFields): string[] {
  const problems: string[] = [];
  if (!fields.title.trim()) problems.push("El título es obligatorio.");
  if (!fields.organizer.trim()) problems.push("Indicá quién organiza.");
  if (!fields.startsAt) problems.push("La fecha y hora de inicio es obligatoria.");
  if (!fields.venueName.trim() || !fields.venueCity.trim()) problems.push("La sede necesita nombre y ciudad.");
  fields.zones.forEach((zone, index) => {
    const number = index + 1;
    if (!ZONE_CODE.test(zone.code)) {
      problems.push(`El código de la zona ${number} lleva de 1 a 8 letras mayúsculas o números.`);
    }
    if (!zone.name.trim()) problems.push(`La zona ${number} necesita un nombre.`);
    if (!/^[1-9]\d*$/.test(zone.amount)) {
      problems.push(
        zone.modality === "NUMBERED"
          ? `La zona ${number} necesita una cantidad de asientos mayor que cero.`
          : `La zona ${number} necesita una capacidad mayor que cero.`,
      );
    }
  });
  return problems;
}

function inputOf(fields: EventFields): EventInput {
  return {
    title: fields.title.trim(),
    description: fields.description.trim(),
    type: fields.type,
    organizer_name: fields.organizer.trim(),
    participants: fields.participants
      .split("\n")
      .map((name) => name.trim())
      .filter(Boolean)
      .map((name) => ({ name })),
    starts_at: localToIso(fields.startsAt),
    venue: {
      name: fields.venueName.trim(),
      city: fields.venueCity.trim(),
      address: fields.venueAddress.trim() || null,
    },
    zones: fields.zones.map((zone) => ({
      code: zone.code,
      name: zone.name.trim(),
      modality: zone.modality,
      seat_count: zone.modality === "NUMBERED" ? Number(zone.amount) : null,
      capacity: zone.modality === "UNNUMBERED" ? Number(zone.amount) : null,
    })),
  };
}

function saveProblem(error: unknown): string {
  switch (statusOf(error)) {
    case 409:
      return STALE_MESSAGE;
    case 422:
      return "El servicio rechazó los datos: revisá las fechas, los códigos de zona y las cantidades.";
    case 403:
      return "Solo quien creó el evento o un ADMIN puede cambiarlo.";
    default:
      return "No se pudo guardar. Revisá tu conexión y volvé a intentar.";
  }
}

function publishProblem(error: unknown): string {
  switch (statusOf(error)) {
    case 422:
      return "Para publicar, el evento necesita al menos una zona y una fecha futura. Guardá los cambios y volvé a intentar.";
    case 409:
      return STALE_MESSAGE;
    default:
      return "No se pudo publicar. Revisá tu conexión y volvé a intentar.";
  }
}

/** The form of mockup catalog/04: general data, venue, participants, zones and the state card. */
function EventEditor({ initial }: { initial: ManagedEvent | null }) {
  const apiFetch = useApiFetch();
  const navigate = useNavigate();
  const [event, setEvent] = useState(initial);
  const [fields, setFields] = useState(() => fieldsOf(initial));
  const [problems, setProblems] = useState<string[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // One key for the whole creation: a retry after a lost answer creates nothing new.
  const [creationKey] = useState(newIdempotencyKey);
  const published = event?.status === "PUBLISHED";

  const set = <K extends keyof EventFields>(key: K, value: EventFields[K]) =>
    setFields((current) => ({ ...current, [key]: value }));
  const setZone = (index: number, change: Partial<ZoneFields>) =>
    set(
      "zones",
      fields.zones.map((zone, position) => (position === index ? { ...zone, ...change } : zone)),
    );

  const run = async (action: () => Promise<void>, problemOf: (error: unknown) => string) => {
    setBusy(true);
    setNotice(null);
    try {
      await action();
    } catch (error) {
      setProblems([problemOf(error)]);
    } finally {
      setBusy(false);
    }
  };

  const save = (submitted: FormEvent) => {
    submitted.preventDefault();
    const found = validate(fields);
    setProblems(found);
    if (found.length > 0) {
      return;
    }
    const body = inputOf(fields);
    void run(async () => {
      if (event === null) {
        const created = await apiFetch("/api/catalog/manage/events", {
          method: "POST",
          headers: { "Content-Type": "application/json", "Idempotency-Key": creationKey },
          body: JSON.stringify(body),
        }).then((response) => readJson<ManagedEvent>(response));
        navigate(`/manage/events/${created.id}`, { replace: true });
        return;
      }
      const saved = await apiFetch(`/api/catalog/manage/events/${event.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...body, version: event.version }),
      }).then((response) => readJson<ManagedEvent>(response));
      setEvent(saved);
      setNotice("Borrador guardado.");
    }, saveProblem);
  };

  const publish = () => {
    if (event === null) return;
    setProblems([]);
    void run(async () => {
      const done = await apiFetch(`/api/catalog/manage/events/${event.id}/publish`, { method: "POST" }).then(
        (response) => readJson<ManagedEvent>(response),
      );
      setEvent(done);
      setNotice("Evento publicado: ya aparece en el catálogo.");
    }, publishProblem);
  };

  return (
    <section className="py-8">
      <Link to="/manage/events" className="text-sm text-primary underline">
        ← Mis eventos
      </Link>
      <h1 className="mt-2 font-heading text-3xl font-extrabold">
        {event === null ? "Nuevo evento" : published ? "Evento publicado" : "Editar borrador"}
      </h1>

      <form onSubmit={save} noValidate className="mt-6 grid gap-6 lg:grid-cols-[2fr_1fr]">
        <fieldset disabled={published || busy} className="flex flex-col gap-6">
          <Card>
            <CardHeader>
              <CardTitle>Datos generales</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              <div className="flex flex-col gap-1.5 sm:col-span-2">
                <Label htmlFor="title">Título</Label>
                <Input id="title" value={fields.title} onChange={(e) => set("title", e.target.value)} />
              </div>
              <div className="flex flex-col gap-1.5 sm:col-span-2">
                <Label htmlFor="description">Descripción</Label>
                <Textarea
                  id="description"
                  value={fields.description}
                  onChange={(e) => set("description", e.target.value)}
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="type">Tipo</Label>
                <Select id="type" value={fields.type} onChange={(e) => set("type", e.target.value as EventType)}>
                  {EVENT_TYPES.map((type) => (
                    <option key={type} value={type}>
                      {EVENT_TYPE_LABELS[type]}
                    </option>
                  ))}
                </Select>
              </div>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="starts-at">Fecha y hora de inicio</Label>
                <Input
                  id="starts-at"
                  type="datetime-local"
                  value={fields.startsAt}
                  onChange={(e) => set("startsAt", e.target.value)}
                />
              </div>
              <div className="flex flex-col gap-1.5 sm:col-span-2">
                <Label htmlFor="organizer">Organiza</Label>
                <Input id="organizer" value={fields.organizer} onChange={(e) => set("organizer", e.target.value)} />
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Sede</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="venue-name">Nombre de la sede</Label>
                <Input id="venue-name" value={fields.venueName} onChange={(e) => set("venueName", e.target.value)} />
              </div>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="venue-city">Ciudad</Label>
                <Input id="venue-city" value={fields.venueCity} onChange={(e) => set("venueCity", e.target.value)} />
              </div>
              <div className="flex flex-col gap-1.5 sm:col-span-2">
                <Label htmlFor="venue-address">Dirección (opcional)</Label>
                <Input
                  id="venue-address"
                  value={fields.venueAddress}
                  onChange={(e) => set("venueAddress", e.target.value)}
                />
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Quienes participan</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-1.5">
              <Label htmlFor="participants">Artistas, oradores o equipos (uno por línea)</Label>
              <Textarea
                id="participants"
                value={fields.participants}
                onChange={(e) => set("participants", e.target.value)}
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Zonas</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              {fields.zones.map((zone, index) => {
                const number = index + 1;
                const prefix = `zone-${index}`;
                return (
                  <div key={prefix} className="grid gap-3 rounded-md border border-border p-3 sm:grid-cols-4">
                    <div className="flex flex-col gap-1.5">
                      <Label htmlFor={`${prefix}-code`}>Código</Label>
                      <Input
                        id={`${prefix}-code`}
                        aria-label={`Código de la zona ${number}`}
                        value={zone.code}
                        onChange={(e) => setZone(index, { code: e.target.value.toUpperCase() })}
                      />
                    </div>
                    <div className="flex flex-col gap-1.5">
                      <Label htmlFor={`${prefix}-name`}>Nombre</Label>
                      <Input
                        id={`${prefix}-name`}
                        aria-label={`Nombre de la zona ${number}`}
                        value={zone.name}
                        onChange={(e) => setZone(index, { name: e.target.value })}
                      />
                    </div>
                    <div className="flex flex-col gap-1.5">
                      <Label htmlFor={`${prefix}-modality`}>Modalidad</Label>
                      <Select
                        id={`${prefix}-modality`}
                        aria-label={`Modalidad de la zona ${number}`}
                        value={zone.modality}
                        onChange={(e) => setZone(index, { modality: e.target.value as ZoneModality })}
                      >
                        <option value="NUMBERED">{MODALITY_LABELS.NUMBERED}</option>
                        <option value="UNNUMBERED">{MODALITY_LABELS.UNNUMBERED}</option>
                      </Select>
                    </div>
                    <div className="flex flex-col gap-1.5">
                      <Label htmlFor={`${prefix}-amount`}>
                        {zone.modality === "NUMBERED" ? "Asientos" : "Capacidad"}
                      </Label>
                      <div className="flex gap-2">
                        <Input
                          id={`${prefix}-amount`}
                          aria-label={
                            zone.modality === "NUMBERED"
                              ? `Asientos de la zona ${number}`
                              : `Capacidad de la zona ${number}`
                          }
                          inputMode="numeric"
                          value={zone.amount}
                          onChange={(e) => setZone(index, { amount: e.target.value.trim() })}
                        />
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          aria-label={`Quitar zona ${number}`}
                          onClick={() => set("zones", fields.zones.filter((_, position) => position !== index))}
                        >
                          <Trash2 aria-hidden="true" />
                        </Button>
                      </div>
                    </div>
                  </div>
                );
              })}
              <Button
                type="button"
                variant="outline"
                className="self-start"
                onClick={() => set("zones", [...fields.zones, { code: "", name: "", modality: "NUMBERED", amount: "" }])}
              >
                <Plus aria-hidden="true" />
                Agregar zona
              </Button>
            </CardContent>
          </Card>
        </fieldset>

        <aside className="flex flex-col gap-4">
          <Card>
            <CardHeader>
              <CardTitle>Estado</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              {event === null ? (
                <p className="text-sm text-muted-foreground">Se guarda como borrador; después lo publicás.</p>
              ) : (
                <>
                  <p className="flex items-center gap-2">
                    <StatusBadge status={event.status} />
                    <span className="text-sm text-muted-foreground">Versión {event.version}</span>
                  </p>
                  {published ? (
                    <Button asChild variant="outline">
                      <Link to={`/events/${event.id}`}>Ver en el catálogo</Link>
                    </Button>
                  ) : null}
                </>
              )}
              {published ? null : (
                <>
                  <Button type="submit" disabled={busy}>
                    Guardar borrador
                  </Button>
                  {event !== null ? (
                    <Button type="button" variant="secondary" disabled={busy} onClick={publish}>
                      Publicar
                    </Button>
                  ) : null}
                </>
              )}
              {notice ? (
                <p role="status" className="text-sm font-medium text-green-700">
                  {notice}
                </p>
              ) : null}
            </CardContent>
          </Card>
          {problems.length > 0 ? (
            <Alert variant="destructive">
              <ul className="list-disc pl-4">
                {problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            </Alert>
          ) : null}
        </aside>
      </form>
    </section>
  );
}

/** /manage/events/new and /manage/events/:eventId (Req: An owner creates, edits and publishes a draft). */
export function EventEditorPage() {
  const { eventId } = useParams();
  const apiFetch = useApiFetch();
  const path = eventId ? `/api/catalog/manage/events/${encodeURIComponent(eventId)}` : null;
  const event = useResource(path, (signal) =>
    apiFetch(path ?? "", { signal }).then((response) => readJson<ManagedEvent>(response)),
  );

  if (!eventId) {
    return <EventEditor key="new" initial={null} />;
  }
  if (event.error) {
    return (
      <section className="py-16 text-center">
        <h1 className="font-heading text-3xl font-bold">
          {statusOf(event.error) === 404 ? "Evento no encontrado" : "No pudimos cargar el evento"}
        </h1>
        <Link className="mt-4 inline-block text-primary underline" to="/manage/events">
          Volver a Mis eventos
        </Link>
      </section>
    );
  }
  if (!event.data || event.loading) {
    return (
      <p role="status" className="py-16 text-center text-muted-foreground">
        Cargando evento…
      </p>
    );
  }
  return <EventEditor key={eventId} initial={event.data} />;
}

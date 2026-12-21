import {
  ArrowRight,
  CalendarDays,
  Drama,
  LayoutGrid,
  type LucideIcon,
  MapPin,
  Music,
  Presentation,
  Sparkles,
  Tent,
  Trophy,
} from "lucide-react";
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
import { EVENT_TYPE_LABELS, MODALITY_LABELS, formatDate, formatDayMonth, monthRange, plural } from "@/lib/format";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 6;

/** The categories of the catalog (GoPass identity, D-38: categories with icons); "" is every type. */
const CATEGORIES: { type: EventType | ""; label: string; icon: LucideIcon }[] = [
  { type: "", label: "Todos", icon: LayoutGrid },
  { type: "CONCERT", label: "Conciertos", icon: Music },
  { type: "FESTIVAL", label: "Festivales", icon: Tent },
  { type: "THEATER", label: "Teatro", icon: Drama },
  { type: "SPORTS", label: "Deportes", icon: Trophy },
  { type: "CONFERENCE", label: "Conferencias", icon: Presentation },
  { type: "OTHER", label: "Otros", icon: Sparkles },
];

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

/** A card of the catalog (mockup catalog/01): a large cover with the date, then type, venue and zones. */
export function EventCard({ event }: { event: PublicEvent }) {
  return (
    <article className="lift group relative flex flex-col overflow-hidden rounded-card border border-white bg-card shadow-card">
      <div className="bg-brand relative aspect-[16/10] overflow-hidden">
        <img
          src={eventImage(event.type, event.id)}
          alt=""
          loading="lazy"
          className="absolute inset-0 size-full object-cover transition-transform duration-500 group-hover:scale-105"
        />
        <div className="absolute inset-0 bg-gradient-to-t from-black/50 via-transparent to-transparent" />
        <Badge className="glass absolute left-3 top-3 text-foreground">{EVENT_TYPE_LABELS[event.type]}</Badge>
        <span className="absolute bottom-3 left-3 inline-flex items-center gap-1.5 rounded-full bg-white px-3 py-1 text-sm font-semibold shadow-sm">
          <CalendarDays className="size-4 text-primary" aria-hidden="true" />
          {formatDayMonth(event.starts_at)}
        </span>
      </div>
      <div className="flex flex-1 flex-col gap-2 p-5">
        <h2 className="font-heading text-lg font-bold leading-tight">
          {/* The link covers the whole card, so a tap anywhere opens the event. */}
          <Link to={`/events/${event.id}`} className="after:absolute after:inset-0 group-hover:text-primary">
            {event.title}
          </Link>
        </h2>
        <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
          <MapPin className="size-4 shrink-0" aria-hidden="true" />
          {event.venue.name} · {event.venue.city}
        </p>
        <p className="text-xs text-muted-foreground">{formatDate(event.starts_at)}</p>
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

/** The welcome of the catalog, with the slogan of the identity (D-38). */
function Hero() {
  return (
    <div className="relative grid items-center gap-8 overflow-hidden rounded-[28px] border border-white bg-white/70 p-8 shadow-card md:grid-cols-[1.1fr_1fr] md:p-12">
      <div className="relative z-10">
        <h1 className="font-heading text-4xl font-extrabold leading-[1.05] tracking-tight md:text-5xl">
          Viví tus eventos,
          <span className="text-brand block">conseguí tus entradas.</span>
        </h1>
        <p className="mt-4 text-lg text-muted-foreground">Conciertos, festivales, teatro, deportes y mucho más.</p>
        <Button asChild size="lg" className="mt-6">
          <a href="#catalogo">
            Explorá eventos
            <ArrowRight aria-hidden="true" />
          </a>
        </Button>
      </div>
      <div className="relative hidden h-72 md:block">
        <div className="bg-brand absolute -right-16 -top-16 size-72 rounded-full opacity-20 blur-3xl" />
        <img
          src="/images/events/concert-1.jpg"
          alt=""
          className="absolute inset-0 size-full rounded-[32px] object-cover shadow-[0_24px_60px_-20px_rgb(124_58_237/60%)] [clip-path:polygon(12%_0,100%_0,100%_100%,0_100%)]"
        />
      </div>
    </div>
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
  const chooseCategory = (type: EventType | "") => {
    setDraft((current) => ({ ...current, type }));
    setFilters((current) => ({ ...current, type, offset: 0 }));
  };
  const goTo = (offset: number) => setFilters((current) => ({ ...current, offset }));
  const page = events.data;

  return (
    <section className="py-8">
      <Hero />

      <div role="group" aria-label="Categorías" className="-mx-2 mt-6 flex gap-3 overflow-x-auto px-2 py-2">
        {CATEGORIES.map(({ type, label, icon: Icon }) => {
          const active = filters.type === type;
          return (
            <button
              key={label}
              type="button"
              aria-pressed={active}
              onClick={() => chooseCategory(type)}
              className={cn(
                "flex shrink-0 items-center gap-2 rounded-full border px-4 py-2.5 text-sm font-semibold transition-all",
                active
                  ? "bg-brand border-transparent text-white shadow-[0_8px_20px_-8px_rgb(124_58_237/60%)]"
                  : "border-white bg-white text-foreground/80 shadow-card hover:-translate-y-px hover:text-primary",
              )}
            >
              <Icon className="size-4" aria-hidden="true" />
              {label}
            </button>
          );
        })}
      </div>

      <div id="catalogo" className="mt-8 flex scroll-mt-24 flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="font-heading text-2xl font-bold tracking-tight">Próximos eventos</h2>
          <p className="mt-1 text-sm text-muted-foreground">Encontrá tu próximo show, obra, partido o festival.</p>
        </div>
        <form onSubmit={applyFilters} className="glass flex flex-wrap items-end gap-3 rounded-card p-3 shadow-card">
          <div className="flex min-w-40 flex-col gap-1">
            <Label htmlFor="filter-type" className="px-1 text-xs text-muted-foreground">
              Tipo
            </Label>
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
          <div className="flex min-w-40 flex-col gap-1">
            <Label htmlFor="filter-month" className="px-1 text-xs text-muted-foreground">
              Mes
            </Label>
            <Input
              id="filter-month"
              type="month"
              value={draft.month}
              onChange={(changed) => setDraft({ ...draft, month: changed.target.value })}
            />
          </div>
          <Button type="submit">Filtrar</Button>
        </form>
      </div>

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
            <div className="mt-3 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
              {page.items.map((event) => (
                <EventCard key={event.id} event={event} />
              ))}
            </div>
          )}
          {page.total > 0 ? (
            <nav aria-label="Páginas" className="mt-8 flex items-center justify-between gap-4">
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

/**
 * Cover photos of the events. The catalog has no image field, so the type chooses the set and the event id chooses
 * one photo of it: the same event always shows the same photo. The photos are from Unsplash (free license, see
 * public/images/events/README.md) and are served by the frontend itself.
 */
import type { EventType } from "@/api/types";

const PHOTOS_PER_TYPE: Record<EventType, number> = {
  CONCERT: 3,
  THEATER: 3,
  SPORTS: 4,
  CONFERENCE: 3,
  FESTIVAL: 3,
  OTHER: 3,
};

/** A small stable hash (FNV-1a) of the id. */
function hashOf(id: string): number {
  let hash = 0x811c9dc5;
  for (let index = 0; index < id.length; index += 1) {
    hash ^= id.charCodeAt(index);
    hash = Math.imul(hash, 0x01000193);
  }
  return hash >>> 0;
}

export function eventImage(type: EventType, id: string): string {
  // A type added to the catalog later falls back to the generic photos.
  const known: EventType = type in PHOTOS_PER_TYPE ? type : "OTHER";
  return `/images/events/${known.toLowerCase()}-${(hashOf(id) % PHOTOS_PER_TYPE[known]) + 1}.jpg`;
}

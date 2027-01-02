// The crew pages' shared facts and wording rules. The data is data/crew.json, built from the crew master (ADR-039).
import crew from "@data/crew.json";

export const data: any = crew;
export const esc = (s: unknown) => String(s ?? "");
export const colorById = (id: string) => data.colors.find((c: any) => c.id === id);
export const mapById = (id: string) => data.maps.find((m: any) => m.id === id);
export const industries: any[] = data.spotsheet.industries;
export const offline: any[] = data.spotsheet.offline;
export const spotName = (id: string) => industries.concat(offline).find((i) => i.id === id)?.name ?? id;

// Links, from a page `root` levels below the site ("../../").
export const spotHref = (root: string, id: string) => `${root}crew/industries/#${id}`;
export const mapHref = (root: string, id: string, archive = false) => `${root}crew/maps/${archive ? "archive/" : ""}${id}/`;
export const sheetSrc = (root: string, file: string) => `${root}crew/maps/generated-sheets/${file}.svg`;

export function pubLine(o: any) {
  return [o.pub && `Publication ${o.pub}`, o.revision && `Revision ${o.revision}`, o.effective && `Effective ${o.effective}`]
    .filter(Boolean)
    .join(" · ");
}

export function mapLede(m: any, archive: boolean) {
  if (archive) return `${m.what} This is the earlier drawing, kept for reference; at the layout use the current ${m.title} map.`;
  const n = (m.switches || []).map((s: any) => String(s.n)).sort((a: any, b: any) => a - b);
  const sw = n.length < 2 ? n.join("") : n.slice(0, -1).join(", ") + " and " + n[n.length - 1];
  return (m.now || m.what) + (sw ? ` A crew lines a route by the switch numbers on it (${sw}) and the track names.` : "");
}

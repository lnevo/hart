// The Plants and Railroads pages' data (data/plants-lineage.json, data/chartiers-lineage.json) as rows of owners, and
// the railroads' year-by-year table, which is worked out from the same rows.
import fs from "node:fs";
import path from "node:path";

const WWW = process.env.HART_WWW || path.resolve("..");
const LOGOS = [path.join(WWW, "../ops/hart-ops/operator_logos/downloads"), path.join(WWW, "assets/logos")];

export interface Owner {
  name: string;
  years: string;
  from: number | null;
  to: number | null;
  maybe?: [number, number];
  made?: string;
  note?: string;
  link?: { href: string; label: string };
  logo?: string;
  pcc?: boolean;
  // the timeline's text for the year it starts; "about" when the year is not certain
  change?: string;
  detail?: string;
  about?: boolean;
  // how the line came to this owner
  handoff?: string;
}
export interface End {
  label: string;
  state?: "open" | "closed";
  text?: string;
  at?: number | null;
  change?: string;
  detail?: string;
}
export interface Row {
  // the lines it stands for in Choose lines
  lines: string;
  id?: string;
  title: string;
  text?: string;
  link?: { href: string; label: string };
  color: string;
  owners: Owner[];
  end?: End;
}

function owners(steps: any[]): Owner[] {
  let handoff: string | undefined;
  return steps.flatMap((step) => {
    if (step.handoff) {
      handoff = step.handoff;
      return [];
    }
    const owner = { ...step, handoff };
    handoff = undefined;
    return [owner];
  });
}

function end(data: any, last: Owner): End | undefined {
  return data && { ...data, label: data.state === "open" ? "Still here" : "Ended", at: last.to };
}

// The lines in the data's order, with the line two of them joined into straight after them.
const groups = (data: any): any[] => {
  const at = data.merge ? Math.max(...data.merge.lanes.map((id: string) => data.lanes.findIndex((l: any) => l.id === id))) : -1;
  return data.lanes.flatMap((lane: any, i: number) => (i === at ? [lane, data.merge] : [lane]));
};
const joined = (data: any) => data.merge.lanes.map((id: string) => data.lanes.find((l: any) => l.id === id).title).join(" + ");

export function rows(data: any): Row[] {
  return groups(data).map((group) => {
    const list = owners(group.steps);
    const close = end(group.end, list[list.length - 1]);
    if (group === data.merge)
      return { lines: group.lanes.join(" "), title: joined(data), text: group.label, color: group.color, owners: list, end: close };
    const joins = data.merge?.lanes.includes(group.id);
    return {
      lines: group.id,
      id: `lane-${group.id}`,
      title: group.title,
      link: group.hart ? { href: "briefing/index.html#industries", label: `On HART: ${group.hart}` } : group.link,
      color: group.color,
      owners: list,
      end: joins ? { label: `Joined ${data.merge.steps[0].from}` } : close,
    };
  });
}

// The plants' rows before the company was broken up.
export const trunk = (data: any): Row => ({
  lines: "trunk",
  title: "Shared start",
  text: "One company after another",
  color: "var(--brand-bg-2)",
  owners: owners(data.trunk),
});

export interface Years {
  headers: string[];
  rows: { years: string; from: number; to: number; cells: string[] }[];
  note: string;
}

// One row for each run of years with the same owners, with overlaps and possible owners.
export function railroadYears(data: any): Years {
  const all = groups(data);
  const latest = data.merge.steps[data.merge.steps.length - 1];
  const out: Years["rows"] = [];
  for (let year = data.years[0]; year <= data.years[1]; year++) {
    const cells = all.map((group) => {
      const names = owners(group.steps).flatMap((o, _i, list) => {
        if (o.from !== null && o.from <= year && (o.to === null || year <= o.to))
          return [group === data.merge && o === list[list.length - 1] && latest.note ? `${o.name} (${latest.note})` : o.name];
        return o.maybe && o.maybe[0] <= year && year <= o.maybe[1] ? [`${o.name} ?`] : [];
      });
      return names.join(" / ") || "—";
    });
    const prev = out[out.length - 1];
    if (prev && prev.cells.every((cell, i) => cell === cells[i])) {
      prev.to = year;
      prev.years = `${prev.from}–${year}`;
    } else out.push({ from: year, to: year, years: String(year), cells });
  }
  return {
    headers: all.map((group) => (group === data.merge ? group.label : group.title)),
    rows: out,
    note: "Each row groups years with the same chart marks. A dash means no mark. A question mark means the railroad may have run it that year.",
  };
}

// A logo's place on the built site (the build copies the logos there after these pages) and its size, from the PNG.
export function logo(file: string) {
  const name = path.basename(file);
  const source = LOGOS.map((dir) => path.join(dir, name)).find((f) => fs.existsSync(f));
  if (!source) throw new Error(`no logo file ${name} in ${LOGOS.join(" or ")}`);
  const head = fs.readFileSync(source).subarray(0, 24);
  if (head.toString("latin1", 1, 4) !== "PNG") throw new Error(`${source} is not a PNG`);
  return { src: `assets/logos/${name}`, width: head.readUInt32BE(16), height: head.readUInt32BE(20) };
}

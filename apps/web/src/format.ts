/** A measured value on the teacher's screens: a few significant digits, no trailing zeros. */
export function fmt(v: number): string {
  const a = Math.abs(v);
  const d = a >= 100 ? 0 : a >= 10 ? 1 : a >= 1 ? 2 : 3;
  return v.toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d === 0 ? 0 : 1 });
}

/** "number · title", without repeating the number when the title already starts with it (inquiry exercises). */
export const heading = (number: string | null | undefined, title: string) =>
  !number || title.startsWith(number) ? title : `${number} · ${title}`;

/**
 * Whether a structured field (subject, action) can be read in the quoted span.
 *
 * The server checks only the span; the fields are the model's paraphrase. A field that does not occur in the
 * quote is not necessarily wrong, but it is the first thing a reviewer should check (ADR-003: the model once
 * filled "action" from the previous sentence of the article). Blind to case and to every space, because PDF text
 * layers split words ("in stituciones").
 */
export function inQuote(field: string | null | undefined, span: string): boolean {
  const norm = (s: string) => s.toLocaleLowerCase("es").normalize("NFC").replace(/\s+/g, "").replace(/[.;:,]+$/, "");
  const f = norm(field ?? "");
  return f.length === 0 || norm(span).includes(f);
}

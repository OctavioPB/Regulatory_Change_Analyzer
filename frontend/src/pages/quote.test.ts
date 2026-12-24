import { describe, expect, it } from "vitest";
import { inQuote } from "./quote";

const span = "Las in stituciones deberán proporcionar al Banco de México la información que al efecto requiera.";

describe("inQuote", () => {
  it("finds a field across PDF split words and case", () => {
    expect(inQuote("las instituciones", span)).toBe(true);
    expect(inQuote("deberán proporcionar al Banco de México la información que al efecto requiera.", span)).toBe(true);
  });
  it("flags a field taken from elsewhere", () => {
    expect(inQuote("deberán proporcionar al cliente un formato de reclamación", span)).toBe(false);
  });
  it("does not flag an empty field", () => {
    expect(inQuote("", span)).toBe(true);
    expect(inQuote(null, span)).toBe(true);
  });
});

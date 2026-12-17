import { describe, expect, it } from "vitest";
import { createSseParser, type SseEvent } from "./sseParser";

const encoder = new TextEncoder();

const STREAM =
  ": ping\n\n" +
  'event: ticket\ndata: {"order_id":"o-1","estado":"ACCEPTED","items":[{"nombre":"Piña y jalapeño ñ"}]}\n\n' +
  ": ping\n\n" +
  "event: ticket\ndata: línea 1\ndata: línea 2\n\n" +
  "event: revoked\ndata: {}\n\n";

const EXPECTED: SseEvent[] = [
  { event: "ticket", data: '{"order_id":"o-1","estado":"ACCEPTED","items":[{"nombre":"Piña y jalapeño ñ"}]}' },
  { event: "ticket", data: "línea 1\nlínea 2" },
  { event: "revoked", data: "{}" },
];

function feed(chunks: Uint8Array[]): SseEvent[] {
  const parser = createSseParser();
  return chunks.flatMap((c) => parser.push(c));
}

describe("createSseParser", () => {
  it("parses a whole stream", () => {
    expect(feed([encoder.encode(STREAM)])).toEqual(EXPECTED);
  });

  it("parser handles split chunks", () => {
    const bytes = encoder.encode(STREAM);
    // Un corte en cada posición posible: dentro de "ñ" (2 bytes), de "\n\n" y de los nombres de campo.
    for (let cut = 1; cut < bytes.length; cut++) {
      expect(feed([bytes.slice(0, cut), bytes.slice(cut)]), `corte en ${cut}`).toEqual(EXPECTED);
    }
    // Y byte a byte.
    expect(feed(Array.from(bytes, (b) => Uint8Array.of(b)))).toEqual(EXPECTED);
  });

  it("ignores ping comments", () => {
    expect(feed([encoder.encode(": ping\n\n: ping\n\n")])).toEqual([]);
  });

  it("accepts CRLF line endings and fields without a space", () => {
    expect(feed([encoder.encode("event:ticket\r\ndata:x\r\n\r\n")])).toEqual([{ event: "ticket", data: "x" }]);
  });

  it("an event without event: field is a message; one without data is dropped", () => {
    expect(feed([encoder.encode("data: hola\n\nevent: ticket\n\n")])).toEqual([{ event: "message", data: "hola" }]);
  });
});

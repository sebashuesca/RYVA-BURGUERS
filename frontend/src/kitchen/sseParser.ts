/**
 * Parser incremental de Server-Sent Events. Los trozos pueden cortarse en cualquier byte
 * (incluso a mitad de un carácter UTF-8 o de "\n\n"): el decoder y el búfer lo absorben.
 */

export type SseEvent = { event: string; data: string };

export function createSseParser(): { push(chunk: Uint8Array): SseEvent[] } {
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let eventName = "";
  let dataLines: string[] = [];

  function dispatch(out: SseEvent[]) {
    if (dataLines.length > 0) out.push({ event: eventName || "message", data: dataLines.join("\n") });
    eventName = "";
    dataLines = [];
  }

  function handleLine(line: string, out: SseEvent[]) {
    if (line === "") return dispatch(out);
    if (line.startsWith(":")) return; // comentario (": ping")
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") eventName = value;
    else if (field === "data") dataLines.push(value);
  }

  return {
    push(chunk: Uint8Array): SseEvent[] {
      buffer += decoder.decode(chunk, { stream: true });
      const out: SseEvent[] = [];
      for (;;) {
        const match = /\r\n|\r|\n/.exec(buffer);
        if (!match) break;
        // Un "\r" final puede ser la mitad de "\r\n": se espera al siguiente trozo.
        if (match[0] === "\r" && match.index === buffer.length - 1) break;
        handleLine(buffer.slice(0, match.index), out);
        buffer = buffer.slice(match.index + match[0].length);
      }
      return out;
    },
  };
}

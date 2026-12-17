import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "..");
const MAX_LINES = 300;

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) return sourceFiles(full);
    return /\.(ts|tsx)$/.test(name) ? [full] : [];
  });
}

const files = sourceFiles(SRC);
const rel = (file: string) => relative(SRC, file).split(sep).join("/");
const isTest = (file: string) => /\.test\.tsx?$/.test(file) || rel(file).startsWith("test/");

describe("arquitectura del frontend", () => {
  it("finds source files (guard is not vacuous)", () => {
    expect(files.length).toBeGreaterThan(3);
  });

  it("no ts/tsx file over 300 lines", () => {
    const tooLong = files
      .map((file) => [rel(file), readFileSync(file, "utf8").split("\n").length] as const)
      .filter(([, lines]) => lines > MAX_LINES);
    expect(tooLong).toEqual([]);
  });

  it("no fetch( outside src/api", () => {
    const offenders = files
      .filter((file) => !isTest(file) && !rel(file).startsWith("api/"))
      .filter((file) => /\bfetch\(/.test(readFileSync(file, "utf8")))
      .map(rel);
    expect(offenders).toEqual([]);
  });

  it("never uses EventSource (KDS stream needs Bearer via fetch)", () => {
    const offenders = files
      .filter((file) => !rel(file).startsWith("__tests__/"))
      .filter((file) => /\bEventSource\b/.test(readFileSync(file, "utf8")))
      .map(rel);
    expect(offenders).toEqual([]);
  });
});

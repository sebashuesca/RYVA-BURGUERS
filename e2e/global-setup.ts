/** Siembra el stack `ryva-e2e` y deja listo un ADMIN. Las contraseñas no se imprimen ni se guardan. */

import { execFileSync } from "node:child_process";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { call, rotate } from "./support/api";
import { ADMIN_TOKEN_VAR } from "./support/env";

const REPO_ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const COMPOSE = ["compose", "-p", "ryva-e2e", "--env-file", ".env.e2e", "-f", "docker-compose.yml", "-f", "docker-compose.e2e.yml"];
const SEED = ["exec", "-T", "admin-api", "python", "-m", "backend.scripts.seed_demo", "--reset-dev-passwords"];

function seed(): string {
  try {
    return execFileSync("docker", [...COMPOSE, ...SEED], { cwd: REPO_ROOT, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] });
  } catch {
    // El error original lleva la salida del seeder, con contraseñas: no se propaga.
    throw new Error("seed_demo falló en ryva-e2e. Compruébalo con: scripts/e2e_stack.ps1 -Action up");
  }
}

export default async function globalSetup(): Promise<void> {
  const health = await call("/health").catch(() => null);
  if (health?.status !== 200) throw new Error("El stack E2E no responde. Levántalo con: scripts/e2e_stack.ps1 -Action up");

  const admin = seed().split(/\r?\n/).map((line) => line.split("\t")).find(([rol]) => rol === "ADMIN");
  if (!admin) throw new Error("seed_demo no devolvió la cuenta ADMIN");
  process.env[ADMIN_TOKEN_VAR] = (await rotate(admin[1], admin[2])).token;
}

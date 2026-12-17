import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { jsonResponse, queueFetch, renderStaff, seedSession, storedSession } from "../test/staffHarness";

function fill(current: string, next: string, repeat = next) {
  fireEvent.change(screen.getByLabelText(/contraseña actual/i), { target: { value: current } });
  fireEvent.change(screen.getByLabelText(/^nueva contraseña/i), { target: { value: next } });
  fireEvent.change(screen.getByLabelText(/repite/i), { target: { value: repeat } });
  fireEvent.click(screen.getByRole("button", { name: /guardar/i }));
}

describe("PasswordChangePage", () => {
  it("password page hints 12–128 and shows server 422 detail", async () => {
    seedSession({ mustChangePassword: true });
    queueFetch(
      jsonResponse(422, { detail: "La contraseña no puede contener tu usuario de correo", code: "invalid_command" }),
    );
    renderStaff("/staff/password");
    expect(screen.getByText(/entre 12 y 128 caracteres/i)).toBeInTheDocument();
    fill("Temporal-123456", "ana-ana-ana-ana");
    expect(await screen.findByRole("alert")).toHaveTextContent("La contraseña no puede contener tu usuario de correo");
    expect(storedSession()?.token).toBe("tok-1");
  });

  it("wrong current password shows an error and keeps the session", async () => {
    seedSession({ mustChangePassword: true });
    queueFetch(jsonResponse(401, { detail: "Contraseña actual incorrecta", code: "invalid_credentials" }));
    renderStaff("/staff/password");
    fill("mala", "Otra-clave-segura-1");
    expect(await screen.findByRole("alert")).toHaveTextContent("Contraseña actual incorrecta");
    expect(storedSession()).not.toBeNull();
  });

  it("mismatched repeat is rejected locally without calling the API", () => {
    seedSession({ mustChangePassword: true });
    const fetchMock = queueFetch();
    renderStaff("/staff/password");
    fill("Temporal-123456", "Otra-clave-segura-1", "Otra-clave-segura-2");
    expect(screen.getByRole("alert")).toHaveTextContent(/no coinciden/i);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("without session goes to login", async () => {
    renderStaff("/staff/password");
    expect(await screen.findByRole("heading", { name: /acceso del personal/i })).toBeInTheDocument();
  });
});

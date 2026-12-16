import { expect, test } from "@playwright/test";
import { login } from "./helpers";

test.beforeEach(async ({ page }) => {
  await login(page);
});

test("lista aislada, selección y evidencia sintética", async ({ page }) => {
  await expect(page.getByRole("button", { name: /Maya Chen/ })).toBeVisible();
  await expect(page.getByText("Omar Haddad")).toHaveCount(0);
  await page.getByRole("button", { name: "Ver evidencia" }).first().click();
  await expect(page.getByText("CV SINTÉTICO", { exact: true })).toBeVisible();
  await expect(page.getByText("cv-sintetico-diana-ortiz.pdf", { exact: true })).toBeVisible();
});

test("muestra el resumen completo sólo después de done", async ({ page }) => {
  await page.getByRole("button", { name: "Generar resumen" }).click();
  await expect(page.getByText("Resumen completo", { exact: true }).first()).toBeVisible();
  await expect(page.getByText(/Diana Ortiz tiene 5 años/)).toBeVisible();
});

test("detiene un stream activo", async ({ page }) => {
  await page.getByRole("button", { name: "Generar resumen" }).click();
  await page.getByRole("button", { name: "Detener resumen" }).click();
  await expect(page.getByText("Resumen detenido", { exact: true }).first()).toBeVisible();
});

test("expone error, request ID y reintenta", async ({ page }) => {
  let fail = true;
  const frontendOrigin = new URL(
    process.env.CRIBA_FRONTEND_URL ?? "http://127.0.0.1:3000",
  ).origin;
  await page.route("**/resumen/stream", async (route) => {
    if (fail) {
      fail = false;
      await route.fulfill({
        status: 503,
        headers: {
          "content-type": "application/json",
          "x-request-id": "request-simulado",
          "access-control-allow-origin": frontendOrigin,
          "access-control-expose-headers": "X-Request-ID",
        },
        body: JSON.stringify({ message: "Fallo preparado para la prueba." }),
      });
    } else {
      await route.continue();
    }
  });
  await page.getByRole("button", { name: "Generar resumen" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "request-simulado" })).toBeVisible();
  await page.getByRole("button", { name: "Reintentar" }).click();
  await expect(page.getByText("Resumen completo", { exact: true }).first()).toBeVisible();
});

test("hace visible el estado de carga del CV", async ({ page }) => {
  await page.route("**/cvs", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 350));
    await route.continue();
  });
  await page.getByLabel("Seleccionar PDF").setInputFiles({
    name: "cv-sintetico-prueba.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4\nCV SINTETICO · CASO FICTICIO\n"),
  });
  await page.getByRole("button", { name: "Procesar CV" }).click();
  await expect(page.getByRole("button", { name: "Subiendo…" })).toBeVisible();
});

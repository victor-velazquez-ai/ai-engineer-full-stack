import { expect, test } from "@playwright/test";
import { login } from "../helpers";

test("corrige el puesto, persiste y oculta la extracción ajena", async ({ page, request }) => {
  await login(page);
  await page.getByRole("button", { name: "Corregir campo" }).nth(4).click();
  await page.getByLabel("Nuevo valor de Puesto actual").fill("Lead Operations Analyst");
  await page.getByRole("button", { name: "Guardar corrección" }).click();
  await page.reload();
  await login(page);
  await expect(page.getByText("Lead Operations Analyst")).toBeVisible();

  const foreign = await request.patch(
    "http://127.0.0.1:8000/panel/extracciones/ext-cv-meridian-diana/campos/current_title",
    {
      headers: {
        Authorization: `Basic ${Buffer.from(`marcus:${process.env.CRIBA_TEST_MARCUS_PASSWORD ?? ""}`).toString("base64")}`,
      },
      data: { value: "No debe verse" },
    },
  );
  expect(foreign.status()).toBe(404);
});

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

  const session = await request.post("http://127.0.0.1:8000/auth/login", {
    data: { username: "marcus", password: process.env.CRIBA_TEST_MARCUS_PASSWORD ?? "" },
  });
  const { access_token: token } = await session.json();
  const foreign = await request.patch(
    "http://127.0.0.1:8000/panel/extracciones/ext-cv-meridian-diana/campos/current_title",
    {
      headers: {
        Authorization: `Bearer ${token}`,
      },
      data: { value: "No debe verse" },
    },
  );
  expect(foreign.status()).toBe(404);
});

import { expect, type Page } from "@playwright/test";

export const SOFIA = {
  username: "sofia",
  password: process.env.CRIBA_TEST_SOFIA_PASSWORD ?? "",
};

export async function login(page: Page) {
  await page.goto("/postulaciones");
  await page.getByLabel("Usuario").fill(SOFIA.username);
  await page.getByLabel("Contraseña").fill(SOFIA.password);
  await page.getByRole("button", { name: "Entrar al panel" }).click();
  await expect(page.getByRole("heading", { name: "Postulaciones" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Diana Ortiz/ })).toBeVisible();
}

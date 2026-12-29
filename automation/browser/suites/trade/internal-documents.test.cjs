const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { register } = require("../../support/accounts.cjs");

browserTest("TRD-01", "Confirm an internal service sale", async (t) => {
  const page = await openPage(t);
  await register(page, "service-sale");
  await page.getByRole("link", { name: "Purchases and sales", exact: true }).click();
  await page.getByRole("link", { name: "Business partners", exact: true }).click();
  await page.getByLabel("Code").fill("CUS-1");
  await page.getByLabel("Name").fill("Customer One");
  await page.getByLabel("Customer").check();
  await page.getByRole("button", { name: "Save catalog entry", exact: true }).click();
  await page.getByText("Catalog entry saved.", { exact: true }).waitFor();

  await page.getByRole("link", { name: "Purchases and sales", exact: true }).last().click();
  await page.getByRole("link", { name: "Items and services", exact: true }).click();
  await page.getByLabel("Code").fill("SVC-1");
  await page.getByLabel("Name").fill("Consulting");
  await page.getByLabel("Unit of measure").fill("hour");
  await page.getByRole("button", { name: "Save catalog entry", exact: true }).click();
  await page.getByText("Catalog entry saved.", { exact: true }).waitFor();

  await page.getByRole("link", { name: "Purchases and sales", exact: true }).last().click();
  await page.getByRole("link", { name: "New service sale", exact: true }).click();
  await page.getByLabel("Internal reference").fill("SALE-01");
  await page.getByLabel("Business partner").selectOption({ label: "CUS-1 · Customer One" });
  await page.getByLabel("Service item").selectOption({ label: "SVC-1 · Consulting" });
  await page.getByLabel("Document date").fill("2026-11-25");
  await page.getByLabel("Quantity").fill("2");
  await page.getByLabel("Unit price (VND)").fill("100000");
  await page.getByLabel("Tax rate (%)").fill("10");
  await page.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("heading", { name: "SALE-01", exact: true }).waitFor();
  await captureEvidence(page, "service-sale-draft");
  await page.getByRole("button", { name: "Confirm internal document", exact: true }).click();
  await page.getByText("220,000 VND", { exact: true }).waitFor();
  await page.locator(".page-heading").getByText("Approved", { exact: true }).waitFor();
  await captureEvidence(page, "service-sale-confirmed");
});

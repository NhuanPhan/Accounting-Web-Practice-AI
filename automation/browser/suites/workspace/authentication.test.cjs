const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { register } = require("../../support/accounts.cjs");

browserTest("AUTH-01", "Owner registration and sign-in", async (t) => {
  const page = await openPage(t);
  const { username, password } = await register(page, "accountant");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await page.getByLabel("Username:", { exact: true }).fill(username);
  await page.getByLabel("Password:", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("heading", { name: "Supplier invoices", exact: true }).waitFor();
  await captureEvidence(page, "workspace");
});

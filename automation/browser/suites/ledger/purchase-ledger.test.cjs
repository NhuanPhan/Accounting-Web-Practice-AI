const assert = require("node:assert/strict");
const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { register } = require("../../support/accounts.cjs");
const { sampleXml, upload } = require("../../support/invoices.cjs");

async function createApprovedPurchase(page) {
  await page.goto("/profile/");
  await page.getByLabel("Workspace tax identifier").fill("0000000002");
  await page.getByRole("button", { name: "Save tax identifier", exact: true }).click();
  await upload(page, [sampleXml]);
  await page.getByRole("link", { name: "example-invoice.xml", exact: true }).click();
  await page.getByRole("button", { name: "Confirm and lock", exact: true }).click();
  await page.getByText("Self-confirmed", { exact: true }).first().waitFor();

  await page.goto("/trade/catalog/partners/");
  await page.locator("#id_code").fill("SUP");
  await page.locator("#id_name").fill("Example supplier");
  await page.locator("#id_tax_identifier").fill("0000000001");
  await page.locator("#id_is_supplier").check();
  await page.getByRole("button", { name: "Save catalog entry", exact: true }).click();
  await page.getByRole("link", { name: "SUP", exact: true }).waitFor();

  await page.goto("/trade/catalog/expenses/");
  await page.locator("#id_code").fill("SERV");
  await page.locator("#id_name").fill("Service expenses");
  await page.getByRole("button", { name: "Save catalog entry", exact: true }).click();
  await page.getByRole("link", { name: "SERV", exact: true }).waitFor();

  await page.goto("/trade/create/purchase/");
  await page.locator("#id_source_review").selectOption({ index: 1 });
  await page.locator("#id_reference").fill("PUR-001");
  await page.locator("#id_partner").selectOption({ label: "SUP · Example supplier" });
  await page.locator("#id_expense_category").selectOption({ label: "SERV · Service expenses" });
  await page.locator("main form button[type=submit]").click();
  await page.getByRole("heading", { name: "PUR-001", exact: true }).waitFor();
  await page.getByRole("button", { name: "Confirm internal document", exact: true }).click();
  await page.getByText("Approved", { exact: true }).first().waitFor();
}

browserTest("LED-01", "Review and post a purchase entry", async (t) => {
  const page = await openPage(t);
  await register(page, "ledger");
  await createApprovedPurchase(page);

  await page.goto("/ledger/settings/");
  for (const [code, name] of [["EXP", "Service cost"], ["PAY", "Payable"], ["VAT", "Input tax"]]) {
    await page.getByLabel("Account code", { exact: false }).fill(code);
    await page.getByLabel("Account name", { exact: false }).fill(name);
    await page.getByRole("button", { name: "Add account", exact: true }).click();
    await page.getByText(code + " · " + name, { exact: true }).waitFor();
  }
  await page.getByLabel("Period name", { exact: false }).fill("November");
  await page.getByLabel("Start date", { exact: false }).fill("2026-11-01");
  await page.getByLabel("End date", { exact: false }).fill("2026-11-30");
  await page.getByRole("button", { name: "Add period", exact: true }).click();
  await page.getByRole("link", { name: /^November/ }).waitFor();

  await page.goto("/ledger/draft/");
  await page.getByLabel("Approved purchase", { exact: false }).selectOption({ label: "PUR-001" });
  await page.getByLabel("Accounting period", { exact: false }).selectOption({ index: 1 });
  await page.getByLabel("Debit account", { exact: false }).selectOption({ label: "EXP · Service cost" });
  await page.getByLabel("Credit account", { exact: false }).selectOption({ label: "PAY · Payable" });
  await page.getByRole("button", { name: "Create draft entry", exact: true }).click();
  await page.getByText("Select a separate tax account for this purchase.", { exact: true }).waitFor();
  await captureEvidence(page, "missing-tax-account");

  await page.getByLabel("Separate tax account", { exact: false }).selectOption({ label: "VAT · Input tax" });
  await page.getByRole("button", { name: "Create draft entry", exact: true }).click();
  const reference = await page.getByRole("heading", { name: /^GL-/ }).textContent();
  await page.getByRole("row", { name: /VAT · Input tax/ }).getByRole("cell", { name: "10,000", exact: true }).waitFor();
  await captureEvidence(page, "draft-amounts");

  await page.getByRole("button", { name: "Post entry", exact: true }).click();
  await page.getByText("Entry posted.", { exact: true }).waitFor();
  await page.getByRole("link", { name: "November", exact: true }).click();
  await page.getByRole("link", { name: reference, exact: true }).waitFor();
  const totals = await page.getByRole("row", { name: /^Total/ }).getByRole("cell").allTextContents();
  assert.deepEqual(totals, ["110,000", "110,000", "—"]);
  await captureEvidence(page, "posted-trial-balance");
  await page.getByRole("link", { name: "EXP · Service cost", exact: true }).click();
  await page.getByRole("link", { name: reference, exact: true }).waitFor();
  await captureEvidence(page, "posted-account-activity");
});

const assert = require("node:assert/strict");
const { browserTest, captureEvidence, fixtureFile, openPage } = require("../../support/run.cjs");
const { register } = require("../../support/accounts.cjs");
const { sampleXml, upload } = require("../../support/invoices.cjs");
const { assertSortCycle } = require("../../support/tables.cjs");

async function previewInvoices(t) {
  const page = await openPage(t);
  await register(page, "reconcile");
  await upload(page, [sampleXml]);
  await page.getByRole("link", { name: "Reconcile", exact: true }).click();
  await page.getByLabel(/Invoice date from/).fill("2026-11-01");
  await page.getByLabel(/Invoice date to/).fill("2026-11-30");
  await page.getByRole("button", { name: "Preview SmartLedger invoices", exact: true }).click();
  await page.getByRole("region", { name: /1 invoice selected/ }).getByRole("link", { name: "example-invoice.xml" }).waitFor();
  return page;
}

async function compare(page, workbook) {
  await page.getByLabel("External purchase register").setInputFiles(fixtureFile(workbook));
  await page.getByRole("button", { name: "Compare registers", exact: true }).click();
  const results = page.getByRole("region", { name: "Reconciliation results", exact: true });
  await results.getByRole("heading", { name: "Reconciliation results", exact: true }).waitFor();
  return results;
}

browserTest("REC-01", "Compare non-matching registers", async (t) => {
  const page = await previewInvoices(t);
  await page.locator("summary").filter({ hasText: "How reconciliation works" }).click();
  await page.getByText(/The comparison pairs invoices by seller tax code/).waitFor();
  await page.getByText("Required headers in row 1", { exact: true }).waitFor();
  await captureEvidence(page, "reconcile-how-it-works");
  await page.locator("summary").filter({ hasText: "How reconciliation works" }).click();
  await captureEvidence(page, "reconcile-smartledger-source");
  await page.getByText("No workbook selected", { exact: true }).waitFor();
  const [chooser] = await Promise.all([
    page.waitForEvent("filechooser"), page.getByLabel("External purchase register").click(),
  ]);
  await chooser.setFiles(fixtureFile("example-invoice.xlsx"));
  await page.getByText("example-invoice.xlsx", { exact: true }).waitFor();
  await captureEvidence(page, "reconcile-workbook-picker");
  await page.getByRole("button", { name: "Compare registers", exact: true }).click();
  const results = page.getByRole("region", { name: "Reconciliation results", exact: true });
  await results.getByRole("cell", { name: /^Missing from workspace invoices/ }).waitFor();
  await results.getByText("Missing from workbook", { exact: true }).waitFor();
  await results.getByText("No shared invoice identifiers in the two sources.", { exact: true }).waitFor();
  assert.equal(await results.getByRole("button", { name: /^Matched/ }).count(), 0);
  await results.getByText("example-invoice.xlsx", { exact: true }).waitFor();
  await results.getByText("Worksheet Invoices", { exact: true }).waitFor();
  await results.getByText("2026-11-01 – 2026-11-30", { exact: true }).waitFor();
  await captureEvidence(page, "reconcile-compared-sources");
  await captureEvidence(page, "reconciliation-exceptions");
});


browserTest("REC-02", "Expand matching invoice values", async (t) => {
  const page = await previewInvoices(t);
  const results = await compare(page, "matching-register.xlsx");
  const matches = page.locator("#matched-invoices");
  const toggle = results.getByRole("button", { name: /^Matched/ });
  assert.equal(await toggle.getAttribute("aria-expanded"), "false");
  assert.equal(await matches.isHidden(), true);
  await captureEvidence(page, "reconcile-matches-collapsed");
  await toggle.press("Enter");
  await matches.getByRole("heading", { name: /Invoice 0000123/ }).waitFor();
  assert.equal(await toggle.getAttribute("aria-expanded"), "true");
  for (const [field, value] of [["Invoice date", "2026-11-25"], ["Currency", "VND"], ["Total", "110,000"]]) {
    const values = matches.getByRole("row", { name: new RegExp("^" + field) }).getByRole("cell");
    assert.deepEqual(await values.allTextContents(), [value, value]);
  }
  await matches.getByText("Row 2", { exact: true }).waitFor();
  await captureEvidence(page, "reconcile-compared-values");
  const desktop = page.viewportSize();
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await captureEvidence(page, "reconcile-compared-values-mobile");
  await page.setViewportSize(desktop);
  await toggle.click();
  assert.equal(await matches.isHidden(), true);
});


browserTest("REC-03", "Field differences and extra columns", async (t) => {
  const page = await previewInvoices(t);
  const results = await compare(page, "different-register.xlsx");
  await results.getByRole("cell", { name: /^Currency differs/ }).waitFor();
  await results.locator(".reconcile-excel-alert").getByText("Currency · SmartLedger VND", { exact: true }).waitFor();
  const difference = results.locator(".reconcile-difference");
  assert.equal(await difference.isHidden(), true);
  assert.equal(await results.getByText("Export date", { exact: true }).isVisible(), false);
  assert.doesNotMatch(await results.getByRole("row", { name: /Currency differs/ }).innerText(), /row 2/i);
  await results.getByRole("button", { name: "View details", exact: true }).click();
  const currency = difference.locator(".field-differs").filter({ hasText: "Currency · F2" });
  await currency.getByText("SmartLedger · VND", { exact: true }).waitFor();
  await currency.getByText("Company Excel · USD", { exact: true }).waitFor();
  await difference.getByText(/Row 2/).waitFor();
  await difference.getByText(/D2\s+Export date/).waitFor();
  await difference.getByText("2026-01-01", { exact: true }).waitFor();
  await difference.getByText(/H2\s+Total Agency/).waitFor();
  await difference.getByText("250", { exact: true }).waitFor();
  await captureEvidence(page, "unmapped-columns-in-invoice-details");
});


browserTest("REC-04", "Saved comparison and history filter", async (t) => {
  const page = await previewInvoices(t);
  const results = await compare(page, "matching-register.xlsx");
  const savedResult = new URL(page.url()).pathname;
  const matches = page.locator("#matched-invoices");
  const toggle = results.getByRole("button", { name: /^Matched/ });
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await page.getByRole("link", { name: "Reconcile", exact: true }).click();
  await page.getByRole("link", { name: "Reconciliation history", exact: true }).click();
  const savedRow = page.getByRole("row", { name: /matching-register\.xlsx/ });
  await savedRow.waitFor();
  await captureEvidence(page, "reconciliation-history");
  await savedRow.getByRole("link", { name: "View results", exact: true }).click();
  assert.equal(new URL(page.url()).pathname, savedResult);
  await toggle.click();
  await matches.getByRole("heading", { name: /Invoice 0000123/ }).waitFor();

  await results.getByRole("link", { name: "New comparison", exact: true }).click();
  await compare(page, "different-register.xlsx");
  await results.getByRole("link", { name: "Reconciliation history", exact: true }).click();
  await page.getByRole("searchbox", { name: /Search history/ }).fill("dif");
  await page.waitForURL(/q=dif$/);
  assert.equal(await page.getByRole("row", { name: /matching-register\.xlsx/ }).count(), 0);
  await page.getByRole("row", { name: /different-register\.xlsx/ }).waitFor();
  await assertSortCycle(page, "Compared on", "date", { q: "dif" });
  await captureEvidence(page, "reconciliation-history-filter");
});


browserTest("REC-05", "Follow up on a saved discrepancy", async (t) => {
  const page = await previewInvoices(t);
  const results = await compare(page, "different-register.xlsx");
  const resultUrl = page.url();
  await results.getByRole("link", { name: "Manage follow-up", exact: true }).click();
  await page.getByRole("heading", { name: "Reconciliation follow-up", exact: true }).waitFor();
  const status = page.getByRole("combobox", { name: /Follow-up status/ });
  assert.equal(await status.inputValue(), "open");
  const assignee = page.getByLabel("Assigned to");
  await assignee.selectOption({ index: 1 });
  await status.selectOption("in_progress");
  await page.getByLabel("Follow-up note").fill("Check the numbers against the supplier XML.");
  await page.getByRole("button", { name: "Save follow-up", exact: true }).click();
  await page.getByText("Reconciliation follow-up saved.", { exact: true }).waitFor();
  await page.getByText("Open → In progress", { exact: true }).waitFor();
  await captureEvidence(page, "in-progress");
  await status.selectOption("resolved");
  await page.getByLabel("Follow-up note").fill("The workbook was verified.");
  await page.getByRole("button", { name: "Save follow-up", exact: true }).click();
  await page.getByText("In progress → Resolved", { exact: true }).waitFor();
  await captureEvidence(page, "resolved-history");
  await page.getByRole("link", { name: "Reconciliation results", exact: true }).click();
  assert.equal(page.url(), resultUrl);
  await results.getByRole("cell", { name: /Resolved/ }).waitFor();
  await results.getByRole("cell", { name: /^Currency differs/ }).waitFor();
});

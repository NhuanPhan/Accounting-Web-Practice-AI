const assert = require("node:assert/strict");
const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { register } = require("../../support/accounts.cjs");
const { download, sampleXml, upload } = require("../../support/invoices.cjs");
const { assertSortCycle } = require("../../support/tables.cjs");

browserTest("RPT-01", "Invoice and batch purchase costs", async (t) => {
  const page = await openPage(t);
  await register(page, "cost");
  await upload(page, [sampleXml]);
  await page.getByRole("link", { name: "example-invoice.xml", exact: true }).click();
  await page.locator("#purchase-cost summary").click();
  await page.getByLabel("Project or trip code").fill("ct-01");
  await page.getByLabel("Expense category").fill("Transport");
  await page.getByLabel("Additional cost before tax").fill("20000");
  await page.getByRole("button", { name: "Save purchase costs", exact: true }).click();
  await page.getByText("Purchase cost saved.", { exact: true }).waitFor();
  await page.locator("#purchase-cost").getByText("120,000", { exact: true }).first().waitFor();
  await captureEvidence(page, "invoice-purchase-cost");
  await page.getByRole("link", { name: "Batch results", exact: false }).click();
  await page.getByRole("link", { name: "View calculations", exact: true }).click();
  await page.getByRole("heading", { name: "Calculations and export", exact: true }).waitFor();
  const reportNav = page.getByRole("navigation", { name: "Calculation report sections" });
  await reportNav.getByRole("link", { name: "Purchase costs", exact: true }).click();
  await page.getByRole("rowheader", { name: "CT-01", exact: true }).waitFor();
  await captureEvidence(page, "batch-purchase-costs");
});


browserTest("RPT-02", "Calculation report sections", async (t) => {
  const page = await openPage(t);
  await register(page, "calculation-sections");
  await upload(page, [sampleXml]);
  await page.getByRole("link", { name: "View calculations", exact: true }).click();
  await page.getByRole("heading", { name: "Calculations and export", exact: true }).waitFor();
  const reportNav = page.getByRole("navigation", { name: "Calculation report sections" });
  await reportNav.getByRole("link", { name: "Batch totals", exact: true }).waitFor();
  assert.equal(await reportNav.getByRole("link", { name: "Batch totals", exact: true }).getAttribute("aria-current"), "page");
  assert.equal(await page.getByRole("heading", { name: "By supplier", exact: true }).count(), 0);
  await captureEvidence(page, "accounting-summary");
  await reportNav.getByRole("link", { name: "By supplier", exact: true }).click();
  await page.getByRole("heading", { name: "By supplier", exact: true }).waitFor();
  assert.equal(await page.getByRole("heading", { name: "Batch totals", exact: true }).count(), 0);
  await reportNav.getByRole("link", { name: "By tax rate", exact: true }).click();
  await page.getByRole("heading", { name: "VAT recorded by rate in XML", exact: true }).waitFor();
  await reportNav.getByRole("link", { name: "Invoice checks", exact: true }).click();
  await page.getByRole("link", { name: "0000123", exact: true }).waitFor();
  assert.ok(await page.locator("#invoice-checks .table-scroll").evaluate(
    (table) => table.scrollWidth <= table.clientWidth
  ), "The invoice checks fit the desktop report width.");
  await captureEvidence(page, "accounting-invoice-checks");
});


browserTest("RPT-03", "Calculation settings and totals", async (t) => {
  const page = await openPage(t);
  await register(page, "calculation-settings");
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await page.getByRole("checkbox", { name: "Break down totals by supplier within each currency" }).check();
  await page.getByRole("checkbox", { name: "Include source subtotals and tax totals" }).check();
  await page.getByRole("button", { name: "Save calculation settings", exact: true }).click();
  await page.getByText("Calculation settings saved.", { exact: true }).waitFor();
  await upload(page, [sampleXml]);
  await page.getByText("Subtotal", { exact: true }).waitFor();
  await page.getByText("100,000", { exact: true }).waitFor();
  await page.getByText("Tax amount", { exact: true }).waitFor();
  await page.getByText("10,000", { exact: true }).waitFor();
  await captureEvidence(page, "totals-with-tax");
});


browserTest("RPT-04", "Saved Excel download", async (t) => {
  const page = await openPage(t);
  await register(page, "workbook-history");
  await upload(page, [sampleXml]);
  await page.getByRole("link", { name: "View calculations", exact: true }).click();
  const workbook = await download(page, page.getByRole("button", { name: "Download Excel", exact: true }));
  assert.match(workbook.name, /^invoice-batch-.+\.xlsx$/);
  assert.equal(workbook.bytes.subarray(0, 2).toString("ascii"), "PK");
  await page.getByRole("link", { name: "History", exact: true }).click();
  await page.getByRole("link", { name: /^Excel exports/ }).click();
  const archived = await download(page, page.getByRole("link", { name: "Download Excel", exact: true }));
  assert.deepEqual(archived.bytes, workbook.bytes);
  await captureEvidence(page, "excel-download-history");
});


browserTest("RPT-05", "History pages and sorting", async (t) => {
  const page = await openPage(t);
  await register(page, "history");
  for (let index = 0; index < 7; index += 1) {
    await upload(page, [sampleXml]);
  }
  for (let index = 0; index < 7; index += 1) {
    await download(page, page.getByRole("button", { name: "Download Excel", exact: true }));
  }
  await page.context().addCookies([{ name: "smartledger_theme", value: "dark", url: new URL(page.url()).origin }]);
  await page.getByRole("link", { name: "History", exact: true }).click();
  await page.getByRole("searchbox", { name: /Search history/ }).fill("example-invoice.xml");
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  const sections = page.getByRole("navigation", { name: "History sections" });
  const batches = page.getByRole("region", { name: "Uploaded batches", exact: true });
  const exports = page.getByRole("region", { name: "Excel exports", exact: true });
  const pages = page.getByRole("navigation", { name: "History pages" });
  assert.equal(await batches.locator("tbody tr").count(), 6);
  assert.equal(await exports.count(), 0);
  await captureEvidence(page, "history-batches-dark");
  await pages.getByRole("link", { name: "2", exact: true }).click();
  await page.getByText("Showing 7–7 of 7", { exact: true }).waitFor();
  assert.equal(await batches.locator("tbody tr").count(), 1);
  await assertSortCycle(page, "Uploaded", "date", { section: "batches", q: "example-invoice.xml" });
  assert.equal(await batches.locator("tbody tr").count(), 6);
  await sections.getByRole("link", { name: /^Excel exports/ }).click();
  assert.equal(await page.getByRole("searchbox", { name: /Search history/ }).inputValue(), "example-invoice.xml");
  assert.equal(await exports.locator("tbody tr").count(), 6);
  assert.equal(await batches.count(), 0);
  await captureEvidence(page, "history-exports-dark");
  await pages.getByRole("link", { name: "Next", exact: true }).click();
  await page.getByText("Showing 7–7 of 7", { exact: true }).waitFor();
  assert.equal(await exports.locator("tbody tr").count(), 1);
  await assertSortCycle(page, "Invoices", "invoices", { section: "exports", q: "example-invoice.xml" });
  assert.equal(await exports.locator("tbody tr").count(), 6);
});


browserTest("RPT-06", "Clear history search and filters", async (t) => {
  const page = await openPage(t);
  await register(page, "history-search");
  await upload(page, [sampleXml]);
  await page.getByRole("link", { name: "History", exact: true }).click();
  await page.getByRole("searchbox", { name: /Search history/ }).fill("not-a-match");
  await page.getByText("No batches match these filters.", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Clear search", exact: true }).click();
  await page.getByRole("link", { name: "View results", exact: true }).waitFor();
  await page.getByRole("searchbox", { name: /Search history/ }).fill("example-invoice.xml");
  await page.getByLabel(/Batch status/).selectOption("processed");
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  await page.getByRole("link", { name: "View results", exact: true }).waitFor();
  await captureEvidence(page, "processing-history-filters");
  await page.getByRole("link", { name: "Clear filters", exact: true }).click();
  assert.equal(await page.getByRole("searchbox", { name: /Search history/ }).inputValue(), "");
});


browserTest("RPT-07", "Batch deletion retains Excel", async (t) => {
  const page = await openPage(t);
  await register(page, "batch-cleanup");
  await upload(page, [sampleXml]);
  const saved = await download(page, page.getByRole("button", { name: "Download Excel", exact: true }));
  await page.getByRole("link", { name: "History", exact: true }).click();
  const batchHistory = page.getByRole("region", { name: "Uploaded batches", exact: true });
  await batchHistory.getByRole("link", { name: "View results", exact: true }).waitFor();
  assert.equal(await page.getByRole("link", { name: "Delete batch", exact: true }).count(), 0);
  await captureEvidence(page, "history-primary-actions");
  await batchHistory.getByRole("button", { name: "More actions", exact: true }).click();
  await batchHistory.getByRole("link", { name: "View calculations", exact: true }).waitFor();
  await captureEvidence(page, "history-batch-menu");
  await page.getByRole("link", { name: "Delete batch", exact: true }).click();
  await page.getByLabel("Also delete the documents listed below", { exact: true }).check();
  await captureEvidence(page, "delete-batch-confirmation");
  await page.getByLabel("I confirm this deletion.", { exact: true }).check();
  await page.getByRole("button", { name: "Delete batch", exact: true }).click();
  await page.getByText("Batch deleted.", { exact: true }).waitFor();
  await page.getByText("No batches yet.", { exact: true }).waitFor();
  await page.getByRole("link", { name: /^Excel exports/ }).click();
  const retained = await download(page, page.getByRole("link", { name: "Download Excel", exact: true }));
  assert.deepEqual(retained.bytes, saved.bytes);
  await captureEvidence(page, "retained-export");
});


browserTest("RPT-08", "Delete a saved Excel export", async (t) => {
  const page = await openPage(t);
  await register(page, "export-cleanup");
  await upload(page, [sampleXml]);
  await download(page, page.getByRole("button", { name: "Download Excel", exact: true }));
  await page.getByRole("link", { name: "History", exact: true }).click();
  await page.getByRole("link", { name: /^Excel exports/ }).click();
  const excelHistory = page.getByRole("region", { name: "Excel exports", exact: true });
  await excelHistory.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("link", { name: "Delete Excel export", exact: true }).click();
  await page.getByLabel("I confirm this deletion.", { exact: true }).check();
  await page.getByRole("button", { name: "Delete Excel export", exact: true }).click();
  await page.getByText("Excel export deleted.", { exact: true }).waitFor();
  await page.getByText("Excel downloads will appear here.", { exact: true }).waitFor();
  await captureEvidence(page, "empty-export-history");
});

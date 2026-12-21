const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { browserTest, captureEvidence, fixtureFile, openPage } = require("../../support/run.cjs");
const { register } = require("../../support/accounts.cjs");
const { download, samplePdf, sampleXml, upload } = require("../../support/invoices.cjs");
const { performanceInvoices } = require("../../fixtures/performance-invoices.cjs");

browserTest("INV-01", "Mixed invoice formats and original", async (t) => {
  const page = await openPage(t);
  await register(page, "mixed");
  const sample = await download(page, page.getByRole("link", { name: "Download a PDF example", exact: true }));
  assert.deepEqual(sample.bytes, await fs.readFile(samplePdf));
  await upload(page, [sampleXml, samplePdf, fixtureFile("example-invoice.xlsx")]);
  await page.getByText("495,000", { exact: true }).waitFor();
  await captureEvidence(page, "mixed-upload-and-totals");
  await page.getByRole("link", { name: "example-invoice.xml", exact: true }).click();
  const original = await download(page, page.getByRole("link", { name: "Download original", exact: true }));
  assert.deepEqual(original.bytes, await fs.readFile(sampleXml));
});


browserTest("INV-02", "Upload twenty XML invoices", async (t) => {
  const page = await openPage(t);
  await register(page, "performance");
  const files = performanceInvoices();
  assert.equal(files.length, 20);
  const started = performance.now();
  await upload(page, files, { selectedEvidence: "selected-filenames" });
  console.log(`20 XML invoices uploaded and results opened in ${Math.round(performance.now() - started)} ms`);
  const results = page.getByRole("region", { name: "File results", exact: true });
  assert.equal(await results.getByText("Included in Excel", { exact: true }).count(), 20);
  await page.getByRole("button", { name: "Download Excel", exact: true }).waitFor();
  await captureEvidence(page, "upload-20-xml-results");
});


browserTest("INV-03", "Invoice pagination and date filter", async (t) => {
  const page = await openPage(t);
  await register(page, "pagination");
  const files = performanceInvoices();
  await upload(page, files);
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  const table = page.getByRole("region", { name: "Documents", exact: true });
  const rows = table.locator("tbody tr");
  const pager = table.getByRole("navigation", { name: "Pages", exact: true });
  const next = pager.getByRole("link", { name: "Next", exact: true });
  const previous = pager.getByRole("link", { name: "Previous", exact: true });
  assert.equal(await previous.count(), 0);
  const seen = [];
  for (const [index, expected] of [6, 6, 6, 2].entries()) {
    await pager.getByText(`Page ${index + 1} of 4`, { exact: true }).waitFor();
    assert.equal(await rows.count(), expected);
    seen.push(...await rows.locator("a.file-link").allTextContents());
    if (index === 1) await captureEvidence(page, "documents-page-2");
    if (index < 3) await next.click();
  }
  assert.deepEqual(seen.toSorted(), files.map((file) => file.name).toSorted());
  assert.equal(await next.count(), 0);
  await previous.click();
  await pager.getByText("Page 3 of 4", { exact: true }).waitFor();

  await page.getByRole("link", { name: "Documents", exact: true }).click();
  const invoiceFiles = page.getByRole("region", { name: "Invoice files", exact: true });
  await invoiceFiles.getByLabel("Invoice date to", { exact: true }).fill("2026-11-08");
  await invoiceFiles.getByRole("button", { name: "Filter", exact: true }).click();
  await invoiceFiles.getByText("Page 1 of 2", { exact: true }).waitFor();
  assert.equal(await invoiceFiles.locator("tbody tr").count(), 6);
  await invoiceFiles.getByRole("link", { name: "Next", exact: true }).click();
  await invoiceFiles.getByText("Page 2 of 2", { exact: true }).waitFor();
  assert.equal(await invoiceFiles.getByLabel("Invoice date to", { exact: true }).inputValue(), "2026-11-08");
  assert.equal(await invoiceFiles.locator("tbody tr").count(), 2);
  assert.equal(new URL(page.url()).hash, "#document-title");
  await invoiceFiles.getByRole("link", { name: "Clear filters", exact: true }).click();
  await invoiceFiles.getByText("Page 1 of 4", { exact: true }).waitFor();
  await captureEvidence(page, "reset-date-filter");
});


browserTest("INV-04", "Partial export excludes invalid files", async (t) => {
  const page = await openPage(t);
  await register(page, "partial");
  const bytes = await fs.readFile(sampleXml);
  await upload(page, [
    { name: "accepted.xml", mimeType: "application/xml", buffer: bytes },
    { name: "repeat.xml", mimeType: "application/xml", buffer: bytes },
    { name: "broken.xml", mimeType: "application/xml", buffer: Buffer.from("<HDon>") },
  ]);
  await page.getByRole("heading", { name: "Duplicates found", exact: true }).waitFor();
  await page.getByText("1 repeated file was automatically excluded from Excel.", { exact: true }).waitFor();
  assert.equal(await page.getByRole("link", { name: "View file results", exact: true }).getAttribute("href"), "#files-title");
  await page.getByText("The same file appears earlier in this batch.", { exact: true }).waitFor();
  await page.getByText("The file could not be read as a safe XML document.", { exact: true }).waitFor();
  const confirm = page.getByRole("checkbox", { name: /Export only the 1 ready invoice/ });
  assert.equal(await confirm.isChecked(), false);
  assert.equal(await confirm.evaluate((input) => input.validity.valueMissing), true);
  await confirm.check();
  await captureEvidence(page, "partial-export-with-exclusions");
  const workbook = await download(page, page.getByRole("button", { name: "Download partial Excel" }));
  assert.equal(workbook.bytes.subarray(0, 2).toString("ascii"), "PK");
});


browserTest("INV-05", "Conflicting invoice review", async (t) => {
  const page = await openPage(t);
  await register(page, "conflict");
  const bytes = await fs.readFile(sampleXml);
  await upload(page, [sampleXml]);
  const conflict = Buffer.from(bytes.toString("utf8").replace("demo</PBan>", "demo-2</PBan>"));
  assert.notDeepEqual(conflict, bytes);
  await upload(page, [{ name: "conflicting.xml", mimeType: "application/xml", buffer: conflict }]);
  await page.getByText(/1 file needs review because it shares invoice details/).waitFor();
  await page.getByRole("link", { name: "conflicting.xml", exact: true }).waitFor();
  await captureEvidence(page, "conflict-review");
});


browserTest("INV-06", "Accent-insensitive supplier search", async (t) => {
  const page = await openPage(t);
  await register(page, "supplier-search");
  await upload(page, [sampleXml]);
  await page.getByRole("link", { name: "Documents", exact: true }).click();
  await page.getByRole("searchbox", { name: "Search", exact: true }).fill("nha cung cap mau");
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  await page.getByText("Nhà cung cấp mẫu", { exact: true }).waitFor();
  await captureEvidence(page, "supplier-found");
  await page.getByRole("searchbox", { name: "Search", exact: true }).fill("no-such-invoice");
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  await page.getByText("No documents match these filters.", { exact: true }).waitFor();
  await captureEvidence(page, "no-results");
});


browserTest("INV-07", "Document deletion and cancel", async (t) => {
  const page = await openPage(t);
  await register(page, "document-cleanup");
  await upload(page, [
    { name: path.basename(sampleXml), mimeType: "application/xml", buffer: await fs.readFile(sampleXml) },
    { name: "wrong-import.xml", mimeType: "application/xml", buffer: Buffer.from("<broken") },
  ]);
  const batch = new URL(page.url()).pathname;
  const wrongFile = page.getByRole("row").filter({ hasText: "wrong-import.xml" });
  assert.equal(await wrongFile.getByRole("link", { name: "Delete document", exact: true }).count(), 0);
  await wrongFile.getByRole("button", { name: "More actions", exact: true }).click();
  await wrongFile.getByRole("link", { name: "Download original", exact: true }).waitFor();
  await captureEvidence(page, "document-actions-menu");
  await wrongFile.getByRole("link", { name: "View related batches", exact: true }).click();
  const linked = page.getByRole("region", { name: "Related batches", exact: true });
  assert.equal(await linked.getByRole("link").getAttribute("href"), batch);
  await page.goto(batch);
  await wrongFile.getByRole("button", { name: "More actions", exact: true }).click();
  await wrongFile.getByRole("link", { name: "Delete document", exact: true }).click();
  await page.getByRole("heading", { name: "Delete document", exact: true }).waitFor();
  const affected = page.getByRole("region", { name: "Affected batches", exact: true });
  assert.equal(await affected.getByRole("link").getAttribute("href"), batch);
  await captureEvidence(page, "delete-document-confirmation");
  await page.getByRole("link", { name: "Cancel", exact: true }).click();
  await wrongFile.getByRole("link", { name: "wrong-import.xml", exact: true }).waitFor();

  await wrongFile.getByRole("button", { name: "More actions", exact: true }).click();
  await wrongFile.getByRole("link", { name: "Delete document", exact: true }).click();
  await page.getByLabel("I confirm this deletion.", { exact: true }).check();
  await page.getByRole("button", { name: "Delete document", exact: true }).click();
  await page.getByText("Document deleted.", { exact: true }).waitFor();
  assert.equal(await wrongFile.count(), 0);
  await page.goto(batch);
  await page.getByText("This document was deleted from the workspace.", { exact: true }).waitFor();
  await captureEvidence(page, "delete-document-batch-exclusion");
});


browserTest("INV-08", "Open invoice and tax portals in new tabs", async (t) => {
  const page = await openPage(t);
  await register(page, "tax-portal");
  const portals = [
    { name: /^Tax Authority Electronic Invoice Portal/, url: "https://hoadondientu.gdt.gov.vn/" },
    { name: /^VNPT Invoice/, url: "https://vnpt-invoice.com.vn/" },
    { name: /^Tax Public Services Portal/, url: "https://dichvucong.gdt.gov.vn/" },
  ];
  const portalSection = page.getByRole("region", { name: "Invoice and tax portals", exact: true });
  const portalLinks = portalSection.getByRole("link");
  const uploadPanel = page.getByRole("region", { name: "Upload invoices", exact: true });
  await portalSection.waitFor();
  assert.equal(await portalLinks.count(), portals.length);
  assert.equal(await uploadPanel.getByRole("region", { name: "Invoice and tax portals" }).count(), 0);
  const desktop = await portalLinks.evaluateAll((links) => links.map((link) => {
    const { top, left } = link.getBoundingClientRect();
    return { top, left };
  }));
  assert.equal(new Set(desktop.map(({ top }) => top)).size, 1);
  assert.equal(new Set(desktop.map(({ left }) => left)).size, portals.length);
  await captureEvidence(page, "invoice-tax-portals");

  const context = page.context();
  const overviewUrl = page.url();
  for (const { name, url } of portals) {
    const link = portalSection.getByRole("link", { name });
    assert.equal(await link.getAttribute("href"), url);
    assert.equal(await link.getAttribute("target"), "_blank");
    assert.match(await link.getAttribute("rel"), /\bnoopener\b/);
    assert.match(await link.getAttribute("rel"), /\bnoreferrer\b/);
    await context.route(url, (route) => route.fulfill({
      contentType: "text/html",
      body: "<h1>Portal test page</h1>",
    }));
    const [portalTab] = await Promise.all([
      context.waitForEvent("page", { timeout: 7000 }),
      link.click(),
    ]);
    await portalTab.getByRole("heading", { name: "Portal test page", exact: true }).waitFor();
    assert.equal(portalTab.url(), url);
    assert.equal(await portalTab.evaluate(() => window.opener === null), true);
    assert.equal(page.url(), overviewUrl);
    await portalTab.close();
  }

  await upload(page, [sampleXml]);
  await page.getByText("Included in Excel", { exact: true }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("link", { name: "Documents", exact: true }).click();
  await portalSection.waitFor();
  assert.equal(await portalLinks.count(), portals.length);
  const mobile = await portalLinks.evaluateAll((links) => links.map((link) => {
    const bounds = link.getBoundingClientRect();
    return {
      top: bounds.top,
      fits: bounds.left >= 0 && bounds.right <= window.innerWidth && link.scrollWidth <= link.clientWidth,
    };
  }));
  assert.equal(new Set(mobile.map(({ top }) => top)).size, portals.length);
  assert.ok(mobile.every(({ fits }) => fits));
  await captureEvidence(page, "invoice-tax-portals-mobile");
});

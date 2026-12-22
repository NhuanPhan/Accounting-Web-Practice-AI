const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { register } = require("../../support/accounts.cjs");
const { download, sampleXml, upload } = require("../../support/invoices.cjs");

browserTest("REG-01", "Review and export a monthly invoice summary", async (t) => {
  const page = await openPage(t);
  await register(page, "invoice-period");
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await page.getByLabel("Workspace tax identifier", { exact: false }).fill("0000000002");
  await page.getByRole("button", { name: "Save tax identifier", exact: true }).click();
  const xml = await fs.readFile(sampleXml, "utf8");
  await upload(page, [
    { name: "example-invoice.xml", mimeType: "application/xml", buffer: Buffer.from(xml) },
    { name: "period-draft.xml", mimeType: "application/xml", buffer: Buffer.from(xml.replace("0000123", "0000124")) },
  ]);
  await page.getByRole("link", { name: "example-invoice.xml", exact: true }).click();
  await page.getByRole("button", { name: "Confirm and lock", exact: true }).click();
  await page.getByText("Self-confirmed", { exact: true }).first().waitFor();

  await page.getByRole("link", { name: "Invoice summary", exact: true }).click();
  await page.getByLabel("Invoice date from", { exact: true }).fill("2026-11-01");
  await page.getByLabel("Invoice date to", { exact: true }).fill("2026-11-30");
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  const totals = page.getByRole("region", { name: "Period totals", exact: true });
  await totals.getByRole("rowheader", { name: "Purchase invoice", exact: true }).waitFor();
  await totals.getByRole("cell", { name: "110,000", exact: true }).waitFor();
  await page.getByRole("link", { name: "0000123", exact: true }).waitFor();
  await captureEvidence(page, "invoice-period-totals");

  await page.getByRole("link", { name: /^Review queue/ }).click();
  await page.getByRole("row").filter({ hasText: "period-draft.xml" })
    .getByText("Needs confirmation", { exact: true }).waitFor();
  assert.equal(await page.getByRole("link", { name: "0000123", exact: true }).count(), 0);
  await captureEvidence(page, "invoice-period-review");

  const workbook = await download(page, page.getByRole("link", { name: "Download Excel", exact: true }));
  assert.equal(workbook.name, "tong-hop-hoa-don-2026-11-01_2026-11-30.xlsx");
  assert.equal(workbook.bytes.subarray(0, 2).toString("ascii"), "PK");
});

browserTest("REG-02", "Export approved purchases for the selected dates", async (t) => {
  const page = await openPage(t);
  await register(page, "period-export");
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await page.getByLabel("Workspace tax identifier", { exact: false }).fill("0000000002");
  await page.getByRole("button", { name: "Save tax identifier", exact: true }).click();
  const xml = await fs.readFile(sampleXml, "utf8");
  await upload(page, [
    { name: "november.xml", mimeType: "application/xml", buffer: Buffer.from(xml) },
    { name: "december.xml", mimeType: "application/xml", buffer: Buffer.from(
      xml.replace("0000123", "0000124").replace("2026-11-25", "2026-12-01")
    ) },
  ]);
  for (const name of ["november.xml", "december.xml"]) {
    await page.getByRole("link", { name, exact: true }).click();
    await page.getByRole("button", { name: "Confirm and lock", exact: true }).click();
    await page.getByText("Self-confirmed", { exact: true }).first().waitFor();
    await page.getByRole("link", { name: /Batch results/ }).click();
  }
  await page.getByRole("link", { name: "Invoice summary", exact: true }).click();
  await page.getByLabel("Invoice date from", { exact: true }).fill("2026-11-01");
  await page.getByLabel("Invoice date to", { exact: true }).fill("2026-11-30");
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  const exported = await download(page, page.getByRole("button", { name: "Export approved purchases for these dates" }));
  assert.match(exported.name, /confirmed\.xlsx$/);
  assert.equal(exported.bytes.subarray(0, 2).toString("ascii"), "PK");
  await page.getByRole("link", { name: "History", exact: true }).click();
  await page.getByRole("link", { name: /^Excel exports\b/ }).click();
  await page.getByRole("link", { name: "Compare this export", exact: true }).click();
  await page.getByText("november.xml", { exact: true }).waitFor();
  assert.equal(await page.getByText("december.xml", { exact: true }).count(), 0);
  await captureEvidence(page, "approved-period-export");
});

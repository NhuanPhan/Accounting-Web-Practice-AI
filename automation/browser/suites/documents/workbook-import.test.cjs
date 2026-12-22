const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const { browserTest, captureEvidence, fixtureFile, openPage } = require("../../support/run.cjs");
const { register } = require("../../support/accounts.cjs");
const { download } = require("../../support/invoices.cjs");

browserTest("XLS-01", "Map and import a workbook register", async (t) => {
  const page = await openPage(t);
  const workbook = fixtureFile("invoice-register.xlsx");
  await register(page, "invoice-register");
  await page.getByRole("link", { name: "Import an Excel register", exact: true }).click();
  const picker = page.locator("[data-workbook-picker]");
  await picker.getByText("No workbook selected", { exact: true }).waitFor();
  await picker.getByText("Choose Excel file", { exact: true }).waitFor();
  await captureEvidence(page, "excel-file-picker");
  const desktop = page.viewportSize();
  await page.setViewportSize({ width: 390, height: 844 });
  const [chooser] = await Promise.all([
    page.waitForEvent("filechooser"), page.getByLabel("Excel workbook", { exact: true }).click(),
  ]);
  await chooser.setFiles(workbook);
  await picker.getByText("invoice-register.xlsx", { exact: true }).waitFor();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await captureEvidence(page, "excel-file-selected-mobile");
  await page.setViewportSize(desktop);
  await page.getByRole("button", { name: "Choose worksheet", exact: true }).click();
  await page.getByLabel("Worksheet", { exact: true }).selectOption("Purchase data");
  await page.getByLabel("Header row", { exact: true }).fill("2");
  await page.getByRole("button", { name: "Read column headings", exact: true }).click();
  await page.getByRole("combobox", { name: "Invoice number", exact: true }).selectOption({ label: "D · Internal invoice ref" });
  assert.equal(await page.getByRole("combobox", { name: "Seller tax code", exact: true }).inputValue(), "2");
  await captureEvidence(page, "mapped-columns");
  await page.getByRole("button", { name: "Preview invoices", exact: true }).click();
  const preview = page.getByRole("region", { name: "Invoice preview", exact: true });
  await preview.getByText(/2 invoices grouped for import/).waitFor();
  await preview.getByText("3, 4", { exact: true }).waitFor();
  await captureEvidence(page, "grouped-preview");
  await preview.getByRole("button", { name: "Save imported invoices", exact: true }).click();
  await page.getByRole("heading", { name: "Batch results", exact: true }).waitFor();
  const results = page.getByRole("region", { name: "Workbook results", exact: true });
  await results.getByText("0000411", { exact: true }).waitFor();
  await results.getByText("0000412", { exact: true }).waitFor();
  await captureEvidence(page, "workbook-results");
  await results.getByRole("row", { name: /0000411/ }).getByRole("link", { name: "invoice-register.xlsx", exact: true }).click();
  const original = await download(page, page.getByRole("link", { name: "Download original", exact: true }));
  assert.deepEqual(original.bytes, await fs.readFile(workbook));
});

browserTest("XLS-02", "Reuse a company workbook mapping", async (t) => {
  const page = await openPage(t);
  const workbook = fixtureFile("invoice-register.xlsx");
  await register(page, "remember-columns");
  await page.getByRole("link", { name: "Import an Excel register", exact: true }).click();
  const importUrl = page.url();

  async function inspectWorkbook() {
    await page.locator("#invoice-register-file").setInputFiles(workbook);
    await page.getByRole("button", { name: "Choose worksheet", exact: true }).click();
    await page.getByLabel("Worksheet", { exact: true }).selectOption("Purchase data");
    await page.getByLabel("Header row", { exact: true }).fill("2");
    await page.getByRole("button", { name: "Read column headings", exact: true }).click();
    return page.getByRole("combobox", { name: "Invoice number", exact: true });
  }

  const firstNumber = await inspectWorkbook();
  await firstNumber.selectOption({ label: "D · Internal invoice ref" });
  const example = page.locator("#workbook-sample-number");
  await example.getByText("D3 · 0000411", { exact: true }).waitFor();
  await captureEvidence(page, "selected-column-example");
  await page.getByRole("button", { name: "Preview invoices", exact: true }).click();
  const preview = page.getByRole("region", { name: "Invoice preview", exact: true });
  await preview.getByRole("checkbox", { name: "Save this mapping for workbooks with the same columns" }).check();
  await preview.getByRole("button", { name: "Save imported invoices", exact: true }).click();
  await page.getByRole("heading", { name: "Batch results", exact: true }).waitFor();

  await page.goto(importUrl);
  const secondNumber = await inspectWorkbook();
  await page.getByText("The saved company mapping matches these column headings. Review it before previewing.", {
    exact: true,
  }).waitFor();
  assert.equal(await secondNumber.inputValue(), "4");
  await example.getByText("D3 · 0000411", { exact: true }).waitFor();
  await captureEvidence(page, "saved-company-mapping");
});

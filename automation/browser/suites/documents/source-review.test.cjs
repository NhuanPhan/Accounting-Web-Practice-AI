const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { register } = require("../../support/accounts.cjs");
const { samplePdf, upload } = require("../../support/invoices.cjs");

browserTest("INV-09", "Trace a PDF field to its source page", async (t) => {
  const page = await openPage(t);
  await register(page, "pdf-provenance");
  await upload(page, [samplePdf]);
  await page.getByRole("link", { name: "smartledger-invoice-example.pdf", exact: true }).click();
  const source = page.locator("#source-fields");
  await source.getByText("Fields extracted from the original file", { exact: true }).click();
  const number = source.getByRole("row", { name: /^Invoice number/ });
  await number.getByText("0000842", { exact: true }).waitFor();
  await number.getByText(/Page 1 · text line/).waitFor();
  await source.scrollIntoViewIfNeeded();
  await captureEvidence(page, "pdf-source-fields");
});

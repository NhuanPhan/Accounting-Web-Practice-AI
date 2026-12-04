const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { captureEvidence } = require("./run.cjs");

const root = path.resolve(__dirname, "../../..");
const sampleXml = path.join(root, "samples", "example-invoice.xml");
const samplePdf = path.join(root, "register", "static", "register", "smartledger-invoice-example.pdf");

async function upload(page, files, { selectedEvidence } = {}) {
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await page.locator('input[type="file"][name="files"]').setInputFiles(files);
  const filenames = files.map(file => typeof file === "string" ? path.basename(file) : file.name);
  assert.deepEqual(await page.locator("[data-selected-files] li").allTextContents(), filenames);
  if (selectedEvidence) await captureEvidence(page, selectedEvidence);
  await page.getByRole("button", { name: "Process files", exact: true }).click();
  await page.getByRole("heading", { name: "Batch results", exact: true }).waitFor();
}

async function download(page, control) {
  const [file] = await Promise.all([page.waitForEvent("download", { timeout: 7000 }), control.click()]);
  return { name: file.suggestedFilename(), bytes: await fs.readFile(await file.path()) };
}

module.exports = { download, samplePdf, sampleXml, upload };

const assert = require("node:assert/strict");
const { browserTest, captureEvidence, fixtureFile, openPage } = require("../../support/run.cjs");
const { inviteMember, register } = require("../../support/accounts.cjs");
const { download, sampleXml, upload } = require("../../support/invoices.cjs");

const invoiceLink = { name: "example-invoice.xml", exact: true };

browserTest("APV-01", "Confirm and compare a saved workbook", async (t) => {
  const page = await openPage(t);
  const account = await register(page, "solo-approval");
  await upload(page, [sampleXml]);
  await upload(page, [sampleXml]);
  await page.getByRole("link", invoiceLink).click();
  const source = page.getByRole("region", { name: "Invoice source", exact: true });
  await source.getByText(account.username, { exact: true }).waitFor();
  await page.getByRole("button", { name: "Confirm and lock", exact: true }).click();

  await page.getByRole("link", { name: "Overview", exact: true }).click();
  const workbook = await download(page, page.getByRole("button", { name: "Export approved register", exact: true }));
  assert.equal(workbook.bytes.subarray(0, 2).toString("ascii"), "PK");

  await page.getByRole("link", { name: "History", exact: true }).click();
  await page.getByRole("link", { name: /^Excel exports/ }).click();
  const exportRow = page.getByRole("row").filter({ hasText: "Confirmed workbook" });
  await exportRow.getByRole("cell", { name: "1", exact: true }).waitFor();
  await exportRow.getByRole("link", { name: "Compare this export", exact: true }).click();
  await page.getByLabel("External purchase register").setInputFiles(fixtureFile("different-total.xlsx"));
  await page.getByRole("button", { name: "Compare registers", exact: true }).click();

  const results = page.getByRole("region", { name: "Reconciliation results", exact: true });
  await results.getByRole("cell", { name: /^Total differs/ }).waitFor();
  await results.getByRole("button", { name: "View details", exact: true }).click();
  const detail = results.locator(".reconcile-difference");
  await detail.getByText(/SmartLedger · 110,000/).waitFor();
  await detail.getByText(/Company Excel · 115,000/).waitFor();
  await detail.getByText("Excel minus SmartLedger · 5,000 VND", { exact: true }).waitFor();
  await captureEvidence(page, "saved-export-total-difference");
});

browserTest("APV-02", "Process the two-step approval queue", async (t) => {
  const owner = await openPage(t);
  const processor = await openPage(t);
  await register(owner, "approval-owner");
  await inviteMember(owner, processor, "approval-processor", "processor");
  await owner.getByRole("link", { name: "Settings", exact: true }).click();
  await owner.getByLabel(/^Invoice approval mode:?$/).selectOption("two_step");
  await owner.getByRole("button", { name: "Save approval mode", exact: true }).click();

  await upload(processor, [sampleXml]);
  await processor.getByRole("link", invoiceLink).click();
  await processor.getByRole("button", { name: "Submit for approval", exact: true }).click();
  assert.equal(await processor.getByRole("button", { name: "Approve and lock", exact: true }).count(), 0);

  await owner.getByRole("link", { name: "Documents", exact: true }).click();
  await owner.getByLabel("Invoice approval", { exact: true }).selectOption("pending");
  await owner.getByRole("button", { name: "Filter", exact: true }).click();
  await owner.getByRole("row").filter({ hasText: "example-invoice.xml" })
    .getByText("Awaiting approval", { exact: true }).waitFor();
  await captureEvidence(owner, "awaiting-approval");
  await owner.getByRole("link", invoiceLink).click();
  await owner.getByRole("button", { name: "Approve and lock", exact: true }).click();
  await owner.getByRole("link", { name: "Overview", exact: true }).click();
  await owner.getByRole("button", { name: "Export approved register", exact: true }).waitFor();
  await captureEvidence(owner, "approved-export-available");
});

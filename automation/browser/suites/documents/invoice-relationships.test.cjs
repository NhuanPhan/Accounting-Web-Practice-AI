const path = require("node:path");
const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { register } = require("../../support/accounts.cjs");
const { upload } = require("../../support/invoices.cjs");

const samples = path.resolve(__dirname, "../../../../samples/phase-2");

browserTest("REL-01", "Apply an approved replacement", async (t) => {
  const page = await openPage(t);
  await register(page, "invoice-relationship");
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await page.getByLabel("Workspace tax identifier", { exact: false }).fill("0000000002");
  await page.getByRole("button", { name: "Save tax identifier", exact: true }).click();
  await upload(page, [path.join(samples, "01-mua-vao.xml"), path.join(samples, "05-hoa-don-thay-the.xml")]);
  const batch = page.url();

  await page.getByRole("link", { name: "01-mua-vao.xml", exact: true }).click();
  await page.getByRole("button", { name: "Confirm and lock", exact: true }).click();
  await page.locator("#invoice-approval").getByText("Self-confirmed", { exact: true }).waitFor();
  await page.goto(batch);
  await page.getByRole("link", { name: "05-hoa-don-thay-the.xml", exact: true }).click();
  await page.locator("#invoice-approval").getByLabel("Note").fill("Checked the source invoice reference");
  await page.getByRole("button", { name: "Confirm and lock", exact: true }).click();

  const relationship = page.getByRole("region", { name: "Replacement invoice", exact: true });
  await relationship.getByText("22,000 VND", { exact: true }).waitFor();
  await captureEvidence(page, "replacement-impact");
  await relationship.getByLabel("Reason").fill("Approved replacement source and checked the amount");
  await relationship.getByRole("button", { name: "Apply invoice relationship", exact: true }).click();
  await relationship.getByText("Relationship applied", { exact: true }).waitFor();
  await captureEvidence(page, "replacement-applied");

  await page.getByRole("link", { name: "Invoice summary", exact: true }).click();
  await page.getByLabel("Invoice date from", { exact: true }).fill("2026-11-01");
  await page.getByLabel("Invoice date to", { exact: true }).fill("2026-11-30");
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  const totals = page.getByRole("region", { name: "Period totals", exact: true });
  await totals.getByRole("cell", { name: "132,000", exact: true }).waitFor();
  await captureEvidence(page, "replacement-period-total");
});

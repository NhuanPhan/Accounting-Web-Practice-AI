const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { randomBytes } = require("node:crypto");
const { existsSync } = require("node:fs");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { after, before, test } = require("node:test");
const { chromium } = require("playwright");
const { performanceInvoices } = require("./fixtures/performance-invoices.cjs");

const root = path.resolve(__dirname, "../..");
const sampleXml = path.join(root, "samples", "example-invoice.xml");
const samplePdf = path.join(root, "register", "static", "register", "smartledger-invoice-example.pdf");
const venvPython = path.join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const python = process.env.SMARTLEDGER_TEST_PYTHON || (existsSync(venvPython) ? venvPython : "python");
const evidenceDir = process.env.SMARTLEDGER_TEST_EVIDENCE_DIR;
const evidencePages = new WeakMap();

let testRoot;
let testData;
let testServer;
let serverClosed = false;
let browser;
let baseUrl;

function startServer() {
  testServer = spawn(python, ["-u", "-m", "tests.browser_server"], {
    cwd: root,
    env: { ...process.env, SMARTLEDGER_TEST_DATA_DIR: testData },
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
  });
  return new Promise((resolve, reject) => {
    let stdout = "";
    let diagnostics = "";
    const timeout = setTimeout(() => reject(new Error("Django test server startup timed out.")), 20000);
    testServer.stdout.on("data", (chunk) => {
      stdout = (stdout + chunk).slice(-4000);
      const match = stdout.match(/SMARTLEDGER_TEST_URL=(http:\/\/127\.0\.0\.1:\d+)\r?\n/);
      if (match) {
        clearTimeout(timeout);
        resolve(match[1]);
      }
    });
    testServer.stderr.on("data", (chunk) => {
      diagnostics = (diagnostics + chunk).slice(-4000);
    });
    testServer.once("error", (error) => {
      clearTimeout(timeout);
      reject(error);
    });
    testServer.once("close", (code) => {
      serverClosed = true;
      clearTimeout(timeout);
      reject(new Error(`Django test server stopped (${code}). ${diagnostics}`));
    });
  });
}

before(async () => {
  testRoot = await fs.realpath(os.tmpdir());
  testData = await fs.mkdtemp(path.join(testRoot, "smartledger-e2e-"));
  baseUrl = await startServer();
  const channel = process.env.SMARTLEDGER_TEST_BROWSER_CHANNEL;
  browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
}, { timeout: 35000 });

after(async () => {
  try {
    await browser?.close();
  } finally {
    if (testServer?.pid && !serverClosed) {
      await new Promise((resolve) => {
        testServer.once("close", resolve);
        testServer.kill();
      });
    }
    if (testData) {
      const resolved = await fs.realpath(testData);
      if (path.dirname(resolved) !== testRoot || !path.basename(resolved).startsWith("smartledger-e2e-")) {
        throw new Error("Refusing to remove an unexpected test data directory.");
      }
      await fs.rm(resolved, { recursive: true, force: true });
    }
  }
});

async function openPage(t, options = {}) {
  const context = await browser.newContext({ baseURL: baseUrl, acceptDownloads: true, ...options });
  t.after(() => context.close());
  const page = await context.newPage();
  evidencePages.get(t)?.push(page);
  page.setDefaultTimeout(7000);
  page.setDefaultNavigationTimeout(10000);
  return page;
}

let creationCodeIndex = 0;

function newRegistration(prefix) {
  const suffix = randomBytes(5).toString("hex");
  return {
    username: `${prefix}-${suffix}`,
    password: "Browser-test-" + randomBytes(12).toString("hex"),
    company: `Workspace ${suffix}`,
  };
}

async function fillRegistration(page, { username, password, company }, invite, creationCode) {
  await page.goto("/sign-up/");
  await page.getByLabel("Username:", { exact: true }).fill(username);
  await page.getByLabel("Password:", { exact: true }).fill(password);
  await page.getByLabel("Password confirmation:", { exact: true }).fill(password);
  if (invite) {
    await page.getByLabel("Invitation code:", { exact: true }).fill(invite);
  } else {
    await page.getByLabel("Company name:", { exact: true }).fill(company);
    await page.getByText("I already have a company creation code", { exact: true }).click();
    await page.getByLabel("Company creation code:", { exact: true }).fill(creationCode);
  }
  await page.getByRole("button", { name: "Create account", exact: true }).click();
}

async function register(page, prefix, invite = "", { account = newRegistration(prefix), code = "" } = {}) {
  await fillRegistration(page, account, invite, invite ? "" : code || `synthetic-browser-company-${++creationCodeIndex}`);
  if (!invite) {
    await page.getByText("Company and owner account created successfully. Sign in to open your workspace.", { exact: true }).waitFor();
    if (code) await captureEvidence(page, "87-company-created-sign-in");
    await signIn(page, account.username, account.password);
  }
  await page.getByRole("heading", { name: invite ? "Join request" : "Supplier invoices", exact: true }).waitFor();
  return { ...account, company: invite ? null : account.company };
}

async function approveInvited(owner, applicant, username) {
  await owner.goto("/people/requests/");
  await owner.getByRole("row").filter({ hasText: username })
    .getByRole("button", { name: "Approve request", exact: true }).click();
  await owner.getByText("Join request approved.", { exact: true }).waitFor();
  await applicant.goto("/join-status/");
  await applicant.getByRole("heading", { name: "Supplier invoices", exact: true }).waitFor();
  await owner.goto("/people/");
}

async function signIn(page, username, password) {
  await page.goto("/login/");
  await page.getByLabel("Username:", { exact: true }).fill(username);
  await page.getByLabel("Password:", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

async function openManagedCompany(page, name) {
  await page.getByPlaceholder("Company or member").fill(name);
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  await page.getByRole("link", { name, exact: true }).click();
}

async function assertSortCycle(page, label, column, filters = {}) {
  const header = page.getByRole("columnheader", { name: label, exact: true });
  const sortLink = header.getByRole("link");
  for (const [title, direction, sort] of [
    ["Sort ascending", "ascending", column],
    ["Sort descending", "descending", "-" + column],
    ["Reset sorting", null, null],
  ]) {
    assert.equal(await sortLink.getAttribute("title"), title);
    await sortLink.click();
    const params = new URL(page.url()).searchParams;
    assert.equal(await header.getAttribute("aria-sort"), direction);
    assert.equal(await page.locator("th[aria-sort]").count(), direction ? 1 : 0);
    assert.equal(params.get("sort"), sort);
    for (const [field, value] of Object.entries(filters)) {
      assert.equal(params.get(field), value);
    }
    for (const pageParam of ["page", "batches", "exports"]) {
      assert.equal(params.has(pageParam), false);
    }
  }
}

async function upload(page, files) {
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await page.locator('input[type="file"][name="files"]').setInputFiles(files);
  await page.getByRole("button", { name: "Process files", exact: true }).click();
  await page.getByRole("heading", { name: "Batch results", exact: true }).waitFor();
}

async function download(page, control) {
  const [file] = await Promise.all([page.waitForEvent("download", { timeout: 7000 }), control.click()]);
  return { name: file.suggestedFilename(), bytes: await fs.readFile(await file.path()) };
}

async function captureEvidence(page, name) {
  if (!evidenceDir) return;
  const output = path.resolve(root, evidenceDir);
  await fs.mkdir(output, { recursive: true });
  const filename = name + ".png";
  await page.screenshot({
    path: path.join(output, filename),
    fullPage: true,
    animations: "disabled",
    caret: "hide",
    timeout: 5000,
  });
  console.log("Evidence " + filename);
}

function browserTest(name, options, callback) {
  test(name, options, async (t) => {
    if (!evidenceDir) return callback(t);
    const pages = [];
    evidencePages.set(t, pages);
    try {
      await callback(t);
    } catch (error) {
      const label = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 55).replace(/-$/, "");
      await Promise.all(pages.map(async (page, index) => {
        if (page.isClosed()) return;
        const filename = `failed-${label}-${index + 1}`;
        try {
          await captureEvidence(page, filename);
        } catch (captureError) {
          console.error(`Could not capture ${filename}.png. ${captureError.message}`);
        }
      }));
      throw error;
    }
  });
}

browserTest("register, sign in, upload XML/PDF/XLSX, and reload the same workbook from History", { timeout: 45000 }, async (t) => {
  const page = await openPage(t);
  const { username, password } = await register(page, "accountant");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await page.getByLabel("Username:", { exact: true }).fill(username);
  await page.getByLabel("Password:", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();

  const sample = await download(page, page.getByRole("link", { name: "Download a PDF example", exact: true }));
  assert.deepEqual(sample.bytes, await fs.readFile(samplePdf));
  await upload(page, [sampleXml, samplePdf, path.join(testData, "example-invoice.xlsx")]);
  await page.getByText("495,000", { exact: true }).waitFor();
  await captureEvidence(page, "01-mixed-upload-and-totals");
  await page.getByRole("link", { name: "example-invoice.xml", exact: true }).click();
  const original = await download(page, page.getByRole("link", { name: "Download original", exact: true }));
  assert.deepEqual(original.bytes, await fs.readFile(sampleXml));
  await page.locator("#purchase-cost summary").click();
  await page.getByLabel("Project or trip code").fill("ct-01");
  await page.getByLabel("Expense category").fill("Transport");
  await page.getByLabel("Additional cost before tax").fill("20000");
  await page.getByRole("button", { name: "Save purchase costs", exact: true }).click();
  await page.getByText("Purchase cost saved.", { exact: true }).waitFor();
  await page.locator("#purchase-cost").getByText("120,000", { exact: true }).first().waitFor();
  await captureEvidence(page, "12-invoice-purchase-cost");
  await page.getByRole("link", { name: "Batch results", exact: false }).click();
  await page.getByRole("link", { name: "View calculations", exact: true }).click();
  await page.getByRole("heading", { name: "Calculations and export", exact: true }).waitFor();
  const reportNav = page.getByRole("navigation", { name: "Calculation report sections" });
  await reportNav.getByRole("link", { name: "Batch totals", exact: true }).waitFor();
  assert.equal(await reportNav.getByRole("link", { name: "Batch totals", exact: true }).getAttribute("aria-current"), "page");
  assert.equal(await page.getByRole("heading", { name: "By supplier", exact: true }).count(), 0);
  await captureEvidence(page, "09-accounting-summary");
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
  await captureEvidence(page, "10-accounting-invoice-checks");
  await reportNav.getByRole("link", { name: "Purchase costs", exact: true }).click();
  await page.getByRole("rowheader", { name: "CT-01", exact: true }).waitFor();
  await captureEvidence(page, "13-batch-purchase-costs");

  const workbook = await download(page, page.getByRole("button", { name: "Download Excel", exact: true }));
  assert.match(workbook.name, /^invoice-batch-.+\.xlsx$/);
  assert.equal(workbook.bytes.subarray(0, 2).toString("ascii"), "PK");
  await page.getByRole("link", { name: "History", exact: true }).click();
  await page.getByRole("link", { name: /^Excel exports/ }).click();
  const archived = await download(page, page.getByRole("link", { name: "Download Excel", exact: true }));
  assert.deepEqual(archived.bytes, workbook.bytes);
  await captureEvidence(page, "02-excel-download-history");
});

browserTest("upload 20 XML invoices and page through six documents at a time", { timeout: 45000 }, async (t) => {
  const page = await openPage(t);
  await register(page, "performance");
  const files = performanceInvoices();
  assert.equal(files.length, 20);
  const started = performance.now();
  await upload(page, files);
  console.log(`20 XML invoices uploaded and results opened in ${Math.round(performance.now() - started)} ms`);
  const results = page.getByRole("region", { name: "File results", exact: true });
  assert.equal(await results.getByText("Included in Excel", { exact: true }).count(), 20);
  await page.getByRole("button", { name: "Download Excel", exact: true }).waitFor();
  await captureEvidence(page, "70-upload-20-xml-results");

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
    if (index === 1) await captureEvidence(page, "71-documents-page-2");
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
});

browserTest("show duplicate and invalid files, and require confirmation for a partial download", { timeout: 30000 }, async (t) => {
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
  await captureEvidence(page, "03-partial-export-with-exclusions");
  const workbook = await download(page, page.getByRole("button", { name: "Download partial Excel" }));
  assert.equal(workbook.bytes.subarray(0, 2).toString("ascii"), "PK");
  const conflict = Buffer.from(bytes.toString("utf8").replace("demo</PBan>", "demo-2</PBan>"));
  assert.notDeepEqual(conflict, bytes);
  await upload(page, [{ name: "conflicting.xml", mimeType: "application/xml", buffer: conflict }]);
  await page.getByText(/1 file needs review because it shares invoice details/).waitFor();
  await page.getByRole("link", { name: "conflicting.xml", exact: true }).waitFor();
  await captureEvidence(page, "14-duplicate-invoice-review");
});

browserTest("show six history records at a time and preserve filters between pages and tabs", { timeout: 45000 }, async (t) => {
  const page = await openPage(t);
  await register(page, "history");
  for (let index = 0; index < 7; index += 1) {
    await upload(page, [sampleXml]);
  }
  for (let index = 0; index < 7; index += 1) {
    await download(page, page.getByRole("button", { name: "Download Excel", exact: true }));
  }
  await page.context().addCookies([{ name: "smartledger_theme", value: "dark", url: baseUrl }]);
  await page.getByRole("link", { name: "History", exact: true }).click();
  await page.getByRole("searchbox", { name: /Search history/ }).fill("example-invoice.xml");
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  const sections = page.getByRole("navigation", { name: "History sections" });
  const batches = page.getByRole("region", { name: "Uploaded batches", exact: true });
  const exports = page.getByRole("region", { name: "Excel exports", exact: true });
  const pages = page.getByRole("navigation", { name: "History pages" });
  assert.equal(await batches.locator("tbody tr").count(), 6);
  assert.equal(await exports.count(), 0);
  await captureEvidence(page, "55-history-batches-dark");
  await pages.getByRole("link", { name: "2", exact: true }).click();
  await page.getByText("Showing 7–7 of 7", { exact: true }).waitFor();
  assert.equal(await batches.locator("tbody tr").count(), 1);
  await assertSortCycle(page, "Uploaded", "date", { section: "batches", q: "example-invoice.xml" });
  assert.equal(await batches.locator("tbody tr").count(), 6);
  await sections.getByRole("link", { name: /^Excel exports/ }).click();
  assert.equal(await page.getByRole("searchbox", { name: /Search history/ }).inputValue(), "example-invoice.xml");
  assert.equal(await exports.locator("tbody tr").count(), 6);
  assert.equal(await batches.count(), 0);
  await captureEvidence(page, "56-history-exports-dark");
  await pages.getByRole("link", { name: "Next", exact: true }).click();
  await page.getByText("Showing 7–7 of 7", { exact: true }).waitFor();
  assert.equal(await exports.locator("tbody tr").count(), 1);
  await assertSortCycle(page, "Invoices", "invoices", { section: "exports", q: "example-invoice.xml" });
  assert.equal(await exports.locator("tbody tr").count(), 6);
});

browserTest("filter stored invoices, apply calculation settings, and reconcile a different register", { timeout: 35000 }, async (t) => {
  const page = await openPage(t);
  await register(page, "reconcile");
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

  await page.getByRole("link", { name: "Documents", exact: true }).click();
  await page.getByRole("searchbox", { name: "Search", exact: true }).fill("no-such-invoice");
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  await page.getByText("No documents match these filters.", { exact: true }).waitFor();

  await page.getByRole("link", { name: "Reconcile", exact: true }).click();
  await page.locator("summary").filter({ hasText: "How reconciliation works" }).click();
  await page.getByText(/The comparison pairs invoices by seller tax code/).waitFor();
  await page.getByText("Required headers in row 1", { exact: true }).waitFor();
  await captureEvidence(page, "51-reconcile-how-it-works");
  await page.locator("summary").filter({ hasText: "How reconciliation works" }).click();
  await page.getByLabel(/Invoice date from/).fill("2026-11-01");
  await page.getByLabel(/Invoice date to/).fill("2026-11-30");
  await page.getByRole("button", { name: "Preview SmartLedger invoices", exact: true }).click();
  await page.getByRole("region", { name: /1 invoice selected/ }).getByRole("link", { name: "example-invoice.xml" }).waitFor();
  await captureEvidence(page, "54-reconcile-smartledger-source");
  await page.getByText("No workbook selected", { exact: true }).waitFor();
  const [chooser] = await Promise.all([
    page.waitForEvent("filechooser"), page.getByLabel("External purchase register").click(),
  ]);
  await chooser.setFiles(path.join(testData, "example-invoice.xlsx"));
  await page.getByText("example-invoice.xlsx", { exact: true }).waitFor();
  await captureEvidence(page, "15-reconcile-workbook-picker");
  await page.getByRole("button", { name: "Compare registers", exact: true }).click();
  const results = page.getByRole("region", { name: "Reconciliation results", exact: true });
  await results.getByRole("cell", { name: /^Missing from workspace invoices/ }).waitFor();
  await results.getByText("Missing from workbook", { exact: true }).waitFor();
  await results.getByText("No shared invoice identifiers in the two sources.", { exact: true }).waitFor();
  assert.equal(await results.getByRole("button", { name: /^Matched/ }).count(), 0);
  await results.getByText("example-invoice.xlsx", { exact: true }).waitFor();
  await results.getByText("Worksheet Invoices", { exact: true }).waitFor();
  await results.getByText("2026-11-01 – 2026-11-30", { exact: true }).waitFor();
  await captureEvidence(page, "53-reconcile-compared-sources");
  await captureEvidence(page, "04-reconciliation-exceptions");

  await results.getByRole("link", { name: "New comparison", exact: true }).click();
  await page.getByLabel("External purchase register").setInputFiles(path.join(testData, "matching-register.xlsx"));
  await page.getByRole("button", { name: "Compare registers", exact: true }).click();
  await results.getByRole("heading", { name: "Reconciliation results", exact: true }).waitFor();
  const savedResult = new URL(page.url()).pathname;
  const matches = page.locator("#matched-invoices");
  const toggle = results.getByRole("button", { name: /^Matched/ });
  assert.equal(await toggle.getAttribute("aria-expanded"), "false");
  assert.equal(await matches.isHidden(), true);
  await captureEvidence(page, "57-reconcile-matches-collapsed");
  await toggle.press("Enter");
  await matches.getByRole("heading", { name: /Invoice 0000123/ }).waitFor();
  assert.equal(await toggle.getAttribute("aria-expanded"), "true");
  for (const [field, value] of [["Invoice date", "2026-11-25"], ["Currency", "VND"], ["Total", "110,000"]]) {
    const values = matches.getByRole("row", { name: new RegExp("^" + field) }).getByRole("cell");
    assert.deepEqual(await values.allTextContents(), [value, value]);
  }
  await matches.getByText("Row 2", { exact: true }).waitFor();
  await captureEvidence(page, "58-reconcile-compared-values");
  const desktop = page.viewportSize();
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await captureEvidence(page, "59-reconcile-compared-values-mobile");
  await page.setViewportSize(desktop);
  await toggle.click();
  assert.equal(await matches.isHidden(), true);

  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await page.getByRole("link", { name: "Reconcile", exact: true }).click();
  await page.getByRole("link", { name: "Reconciliation history", exact: true }).click();
  const savedRow = page.getByRole("row", { name: /matching-register\.xlsx/ });
  await savedRow.waitFor();
  await captureEvidence(page, "60-reconciliation-history");
  await savedRow.getByRole("link", { name: "View results", exact: true }).click();
  assert.equal(new URL(page.url()).pathname, savedResult);
  await toggle.click();
  await matches.getByRole("heading", { name: /Invoice 0000123/ }).waitFor();

  await results.getByRole("link", { name: "New comparison", exact: true }).click();
  await page.getByLabel("External purchase register").setInputFiles(path.join(testData, "different-register.xlsx"));
  await page.getByRole("button", { name: "Compare registers", exact: true }).click();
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
  await captureEvidence(page, "65-unmapped-columns-in-invoice-details");
  await results.getByRole("link", { name: "Reconciliation history", exact: true }).click();
  await page.getByRole("searchbox", { name: /Search history/ }).fill("dif");
  await page.waitForURL(/q=dif$/);
  assert.equal(await page.getByRole("row", { name: /matching-register\.xlsx/ }).count(), 0);
  await page.getByRole("row", { name: /different-register\.xlsx/ }).waitFor();
  await assertSortCycle(page, "Compared on", "date", { q: "dif" });
  await captureEvidence(page, "64-reconciliation-history-filter");

  await page.getByRole("link", { name: "History", exact: true }).click();
  await page.getByRole("searchbox", { name: /Search history/ }).fill("not-a-match");
  await page.getByText("No batches match these filters.", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Clear search", exact: true }).click();
  await page.getByRole("link", { name: "View results", exact: true }).waitFor();
  await page.getByRole("searchbox", { name: /Search history/ }).fill("example-invoice.xml");
  await page.getByLabel(/Batch status/).selectOption("processed");
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  await page.getByRole("link", { name: "View results", exact: true }).waitFor();
  await captureEvidence(page, "52-processing-history-filters");
  await page.getByRole("link", { name: "Clear filters", exact: true }).click();
  assert.equal(await page.getByRole("searchbox", { name: /Search history/ }).inputValue(), "");
});

browserTest("enforce invitations, viewer permissions, and separation between workspaces", { timeout: 45000 }, async (t) => {
  const owner = await openPage(t);
  await register(owner, "owner");
  await upload(owner, [sampleXml]);
  const ownerBatch = new URL(owner.url()).pathname;
  await owner.getByRole("link", { name: "Company administration", exact: true }).click();
  await assertSortCycle(owner, "Username", "username");
  await owner.getByLabel("Role:", { exact: true }).selectOption("viewer");
  await owner.getByRole("button", { name: "Generate invitation", exact: true }).click();
  const code = await owner.getByRole("status").locator("code").textContent();
  assert.ok(code);

  const viewer = await openPage(t);
  const member = await register(viewer, "viewer", code);
  await approveInvited(owner, viewer, member.username);
  assert.equal(await viewer.getByRole("button", { name: "Process files" }).count(), 0);
  assert.equal((await viewer.goto(ownerBatch)).status(), 200);
  assert.equal(await viewer.getByRole("button", { name: "Download Excel", exact: true }).count(), 0);
  await captureEvidence(viewer, "05-viewer-batch");
  assert.equal((await viewer.goto("/people/")).status(), 403);

  const outsider = await openPage(t);
  await register(outsider, "outsider");
  assert.equal((await outsider.goto(ownerBatch)).status(), 404);

  await owner.goto("/people/");
  const role = owner.getByRole("row").filter({ hasText: member.username });
  await role.getByLabel(`Role for ${member.username}`).selectOption("processor");
  await role.getByRole("button", { name: "Save role" }).click();
  await owner.getByText("Role updated.", { exact: true }).waitFor();
  await viewer.goto("/");
  await viewer.getByRole("button", { name: "Process files", exact: true }).waitFor();
});

browserTest("keep the main controls usable at a 390-pixel mobile viewport", { timeout: 25000 }, async (t) => {
  const page = await openPage(t, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await register(page, "mobile");
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await page.getByRole("link", { name: "Documents", exact: true }).click();
  await page.getByRole("heading", { name: "Invoice files", exact: true }).waitFor();
  assert.equal(await page.getByRole("link", { name: "Documents", exact: true }).getAttribute("aria-current"), "page");
  await page.getByRole("button", { name: "Process files", exact: true }).waitFor();
  await captureEvidence(page, "06-mobile-documents");
  await upload(page, [sampleXml]);
  await page.getByRole("link", { name: "View calculations", exact: true }).click();
  await page.getByRole("navigation", { name: "Calculation report sections" }).getByRole("link", { name: "By supplier" }).click();
  await page.getByRole("heading", { name: "By supplier", exact: true }).waitFor();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await captureEvidence(page, "11-accounting-suppliers-mobile");
  await page.getByRole("link", { name: "Reconcile", exact: true }).click();
  await page.getByLabel(/Invoice date from/).fill("2026-11-25");
  await page.getByLabel(/Invoice date to/).fill("2026-11-25");
  await page.getByRole("button", { name: "Preview SmartLedger invoices", exact: true }).click();
  await page.getByText("Choose Excel file", { exact: true }).waitFor();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);

  await page.getByRole("link", { name: "History", exact: true }).click();
  const trigger = page.getByRole("button", { name: "More actions", exact: true });
  await trigger.focus();
  await page.keyboard.press("Enter");
  const calculations = page.getByRole("link", { name: "View calculations", exact: true });
  await calculations.waitFor();
  const bounds = await calculations.boundingBox();
  assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= 390);
  await captureEvidence(page, "43-history-actions-mobile");
  await page.keyboard.press("Escape");
  await calculations.waitFor({ state: "hidden" });

  await page.getByRole("link", { name: "Overview", exact: true }).click();
  const recent = page.getByRole("region", { name: "Recent uploads", exact: true });
  const recentBatches = recent.locator(".batch-link");
  await recentBatches.waitFor({ state: "hidden" });
  await recent.getByRole("link", { name: "View history", exact: true }).waitFor();
  await captureEvidence(page, "44-recent-uploads-collapsed");
  await recent.locator("summary").press("Enter");
  await recentBatches.waitFor();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await captureEvidence(page, "45-recent-uploads-expanded");
  await recent.locator("summary").press("Enter");
  await recentBatches.waitFor({ state: "hidden" });
});

browserTest("persist dark mode across pages and keep recent uploads below the full-width upload form", { timeout: 35000 }, async (t) => {
  const page = await openPage(t);
  await register(page, "appearance");
  const lightBackground = await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor);
  await page.getByRole("link", { name: "Utilities", exact: true }).click();
  await page.getByRole("button", { name: "Dark", exact: true }).click();
  assert.equal(await page.getByRole("button", { name: "Dark", exact: true }).getAttribute("aria-pressed"), "true");
  await page.reload();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
  assert.equal(await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme), "dark");
  assert.notEqual(await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor), lightBackground);
  assert.equal(await page.getByRole("link", { name: "Settings", exact: true }).locator("svg.settings-icon").count(), 1);
  assert.equal(await page.getByRole("link", { name: "Company administration", exact: true }).locator("svg.people-icon").count(), 1);
  const colors = await page.evaluate(() => {
    const background = (selector) => getComputedStyle(document.querySelector(selector)).backgroundColor;
    return {
      sidebar: background(".sidebar"),
      workspace: background(".workspace-bar"),
      signOut: background(".sign-out"),
      themeCard: getComputedStyle(document.querySelector(".theme-picker").closest(".card")).backgroundColor,
      selectedTheme: background('.theme-picker [aria-pressed="true"]'),
      otherTheme: background('.theme-picker [aria-pressed="false"]'),
    };
  });
  assert.notEqual(colors.sidebar, colors.workspace);
  assert.notEqual(colors.sidebar, colors.signOut);
  assert.notEqual(colors.themeCard, colors.otherTheme);
  assert.notEqual(colors.selectedTheme, colors.otherTheme);
  await captureEvidence(page, "47-dark-mode-utilities");

  for (let batch = 0; batch < 4; batch++) {
    await upload(page, [sampleXml]);
  }
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  const uploadPanel = page.getByRole("region", { name: "Upload invoices", exact: true });
  const recent = page.getByRole("region", { name: "Recent uploads", exact: true });
  const documents = page.getByRole("region", { name: "Documents", exact: true });
  const uploadBounds = await uploadPanel.boundingBox();
  const recentBounds = await recent.boundingBox();
  const collapsedDocuments = await documents.boundingBox();
  assert.equal(recentBounds.x, uploadBounds.x);
  assert.equal(recentBounds.width, uploadBounds.width);
  assert.ok(recentBounds.y >= uploadBounds.y + uploadBounds.height);
  const collapsedGap = collapsedDocuments.y - recentBounds.y - recentBounds.height;
  assert.ok(collapsedGap >= 0 && collapsedGap < 28);
  await captureEvidence(page, "48-dark-mode-overview-collapsed");
  await recent.locator("summary").click();
  const recentLinks = recent.locator(".batch-link");
  await recentLinks.first().waitFor();
  assert.equal(await recentLinks.count(), 4);
  const positions = await recentLinks.evaluateAll((links) => links.map((link) => link.getBoundingClientRect().top));
  assert.ok(positions.every((top) => top === positions[0]));
  assert.ok((await documents.boundingBox()).y > collapsedDocuments.y);
  await captureEvidence(page, "49-dark-mode-overview-expanded");
  await recent.locator("summary").click();
  assert.equal((await documents.boundingBox()).y, collapsedDocuments.y);

  await page.getByRole("link", { name: "History", exact: true }).click();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
  const historyTabs = page.locator(".history-tabs");
  assert.equal(await historyTabs.getByRole("link", { name: /^Uploaded batches/ }).getAttribute("aria-current"), "page");
  assert.notEqual(
    await historyTabs.getByRole("link", { name: /^Uploaded batches/ }).evaluate((tab) => getComputedStyle(tab).backgroundColor),
    await historyTabs.getByRole("link", { name: /^Excel exports/ }).evaluate((tab) => getComputedStyle(tab).backgroundColor)
  );
  await page.getByRole("button", { name: "More actions", exact: true }).first().click();
  const calculations = page.getByRole("link", { name: "View calculations", exact: true });
  await calculations.waitFor();
  await captureEvidence(page, "50-dark-mode-history");
  await calculations.click();
  const reports = page.getByRole("navigation", { name: "Calculation report sections" });
  await reports.getByRole("link", { name: "By supplier", exact: true }).click();
  assert.equal(await reports.getByRole("link", { name: "By supplier", exact: true }).getAttribute("aria-current"), "page");
  await captureEvidence(page, "72-dark-mode-calculation-navigation");

  await page.getByRole("link", { name: "Utilities", exact: true }).click();
  await page.getByRole("button", { name: "Light", exact: true }).click();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "light");
  assert.equal(await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor), lightBackground);
});

browserTest("open the user guide and switch SmartLedger between English and Vietnamese", { timeout: 40000 }, async (t) => {
  const page = await openPage(t, { viewport: { width: 390, height: 844 } });
  await page.goto("/login/?next=/utilities/");
  await page.getByLabel("Interface language").selectOption("vi");
  await page.getByRole("button", { name: "Apply language", exact: true }).click();
  await page.getByRole("heading", { name: "Đăng nhập", exact: true }).waitFor();
  assert.equal(new URL(page.url()).searchParams.get("next"), "/utilities/");
  await page.getByLabel("Ngôn ngữ giao diện").selectOption("en");
  await page.getByRole("button", { name: "Áp dụng", exact: true }).click();
  await page.getByRole("heading", { name: "Sign in", exact: true }).waitFor();

  await register(page, "bilingual");
  await page.getByRole("link", { name: "Utilities", exact: true }).click();
  await page.getByRole("heading", { name: "User guide", exact: true }).waitFor();
  await page.getByLabel("Interface language").selectOption("vi");
  await page.getByRole("button", { name: "Apply language", exact: true }).click();
  await page.getByRole("heading", { name: "Hướng dẫn sử dụng", exact: true }).waitFor();
  await page.getByRole("navigation").getByRole("link", { name: "Lịch sử", exact: true }).waitFor();
  assert.equal(await page.locator("html").getAttribute("lang"), "vi");
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);

  const guide = page.getByRole("region", { name: "Hướng dẫn sử dụng", exact: true });
  const openSections = guide.locator("details[open]");
  const uploadSection = guide.locator("summary").filter({ hasText: /^Tải hóa đơn lên$/ });
  const historySection = guide.locator("summary").filter({ hasText: /^Tìm lại kết quả trong Lịch sử$/ });
  const cleanupSection = guide.locator("summary").filter({ hasText: /^Dọn dữ liệu nhập nhầm$/ });
  const xmlLink = guide.getByRole("link", { name: "Tải XML mẫu", exact: true });
  assert.equal(await guide.locator("summary").count(), 8);
  assert.equal(await openSections.count(), 0);
  await xmlLink.waitFor({ state: "hidden" });
  await captureEvidence(page, "07-vietnamese-guide-collapsed");

  await uploadSection.press("Enter");
  await guide.getByText("XLSX từ cổng thuế hoặc dịch vụ công", { exact: true }).waitFor();
  await historySection.click();
  await guide.getByRole("link", { name: "Xem lịch sử", exact: true }).waitFor();
  await guide.getByText(/bốn lô mới nhất/).waitFor();
  await xmlLink.waitFor({ state: "hidden" });
  assert.equal(await openSections.count(), 1);
  await historySection.click();
  assert.equal(await openSections.count(), 0);
  await cleanupSection.click();
  await guide.getByText(/Các lô bị ảnh hưởng/).waitFor();
  await captureEvidence(page, "46-vietnamese-guide-cleanup");

  await uploadSection.click();
  await xmlLink.waitFor();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await captureEvidence(page, "08-vietnamese-guide-open");
  const xml = await download(page, xmlLink);
  assert.equal(xml.name, "example-invoice.xml");
  assert.deepEqual(xml.bytes, await fs.readFile(sampleXml));
  await page.getByRole("link", { name: "Mở Tổng quan", exact: true }).click();
  const original = { name: xml.name, mimeType: "application/xml", buffer: xml.bytes };
  await page.locator("#files").setInputFiles(original);
  await page.getByText("1 tệp đã chọn", { exact: true }).waitFor();
  const dollars = Buffer.from(xml.bytes.toString("utf8")
    .replace("VND", "USD").replace("0000123", "0000127")
    .replace("<ThTien>100000", "<ThTien>2199.10000000")
    .replace("<TgTCThue>100000", "<TgTCThue>2199.10000000")
    .replace("<TgTThue>10000", "<TgTThue>196.74000000")
    .replace("110000", "2395.84000000"));
  await page.locator("#files").setInputFiles([original, { name: "example-usd.xml", mimeType: "application/xml", buffer: dollars }]);
  await page.getByRole("button", { name: "Xử lý tệp", exact: true }).click();
  await page.getByRole("heading", { name: "Kết quả lô", exact: true }).waitFor();
  await page.getByText("110.000", { exact: true }).waitFor();
  await page.getByRole("link", { name: "Xem tính toán", exact: true }).click();
  await page.getByText("2.395,84", { exact: true }).waitFor();
  await captureEvidence(page, "16-currency-summary");
  await page.getByRole("link", { name: "Tiện ích", exact: true }).click();
  assert.equal(await page.getByLabel("Ngôn ngữ giao diện").inputValue(), "vi");
  await page.getByLabel("Ngôn ngữ giao diện").selectOption("en");
  await page.getByRole("button", { name: "Áp dụng", exact: true }).click();
  await page.getByRole("heading", { name: "User guide", exact: true }).waitFor();
  assert.equal(await page.locator("html").getAttribute("lang"), "en");
});

browserTest("system owner grants and revokes admin while admin locks and unlocks a standard user", { timeout: 45000 }, async (t) => {
  const founder = await openPage(t);
  const admin = await openPage(t);
  const participant = await openPage(t);
  const colleague = await register(admin, "system-admin");
  const testPassword = "Synthetic-browser-test-only-2026";
  await signIn(participant, "evidence-standard-user", testPassword);
  await participant.getByRole("heading", { name: "Supplier invoices", exact: true }).waitFor();
  await signIn(founder, "evidence-system-owner", testPassword);
  await founder.getByRole("heading", { name: "User administration", exact: true }).waitFor();
  assert.equal(await founder.getByRole("link", { name: "User administration", exact: true })
    .locator("svg.administration-icon").count(), 1);
  await assertSortCycle(founder, "Company owner", "owner");
  await captureEvidence(founder, "66-company-owner-sort-reset");
  await openManagedCompany(founder, colleague.company);
  await assertSortCycle(founder, "Username", "username");
  assert.equal(await founder.getByRole("link", { name: "evidence-standard-user", exact: true }).count(), 0);
  await founder.getByRole("link", { name: colleague.username, exact: true }).click();
  await founder.getByRole("button", { name: "Grant system admin access", exact: true }).click();
  await founder.getByRole("button", { name: "Revoke system admin access", exact: true }).waitFor();
  await founder.getByRole("link", { name: "User administration", exact: true }).first().click();
  await openManagedCompany(founder, colleague.company);
  await founder.getByRole("row").filter({ hasText: colleague.username }).getByText("System admin", { exact: true }).waitFor();
  await captureEvidence(founder, "17-system-user-administration");

  await admin.reload();
  await admin.getByRole("link", { name: "User administration", exact: true }).click();
  await openManagedCompany(admin, "Example Logistics");
  await admin.getByRole("link", { name: "evidence-standard-user", exact: true }).click();
  assert.equal(await admin.getByRole("button", { name: "Grant system admin access", exact: true }).count(), 0);
  await admin.getByLabel("Reason", { exact: true }).fill("   ");
  await admin.getByRole("button", { name: "Lock account", exact: true }).click();
  const lockError = admin.getByRole("alert");
  await lockError.waitFor();
  assert.equal((await lockError.textContent()).trim(), "Enter a reason for changing the account status.");
  await captureEvidence(admin, "24-account-lock-reason-error");
  await admin.getByLabel("Reason", { exact: true }).fill("Scheduled access review");
  await admin.getByRole("button", { name: "Lock account", exact: true }).click();
  await admin.getByRole("button", { name: "Unlock account", exact: true }).waitFor();
  await captureEvidence(admin, "18-locked-user-account");
  const lockedLogin = await openPage(t);
  await signIn(lockedLogin, "evidence-standard-user", testPassword);
  await lockedLogin.getByText(/Please enter a correct username and password/).waitFor();
  assert.equal(new URL(lockedLogin.url()).pathname, "/login/");
  await captureEvidence(lockedLogin, "25-locked-account-login-error");
  await admin.getByLabel("Reason", { exact: true }).fill("Access review complete");
  await admin.getByRole("button", { name: "Unlock account", exact: true }).click();
  await admin.getByRole("button", { name: "Lock account", exact: true }).waitFor();
  await participant.reload();
  await participant.getByRole("button", { name: "Sign in", exact: true }).waitFor();

  await founder.getByRole("link", { name: colleague.username, exact: true }).click();
  await founder.getByRole("button", { name: "Revoke system admin access", exact: true }).click();
  await founder.getByRole("button", { name: "Grant system admin access", exact: true }).waitFor();
  assert.equal((await admin.goto("/system/users/")).status(), 403);
  await founder.getByRole("link", { name: "Audit log", exact: true }).click();
  for (const activity of ["Granted admin", "Revoked admin", "Locked account", "Unlocked account"]) {
    await founder.getByRole("cell", { name: activity, exact: true }).waitFor();
  }
  await founder.getByRole("searchbox", { name: "User", exact: true }).fill("evidence-system-owner");
  await founder.getByRole("button", { name: "Filter", exact: true }).click();
  await assertSortCycle(founder, "Date", "date", { user: "evidence-system-owner" });
  await founder.getByRole("columnheader", { name: "Date", exact: true }).getByRole("link").click();
  await assertSortCycle(founder, "User", "user", { user: "evidence-system-owner" });
  assert.equal(await founder.getByRole("searchbox", { name: "User", exact: true }).inputValue(), "evidence-system-owner");
  await captureEvidence(founder, "67-audit-sort-reset");
});

browserTest("provision a company, audit its rename, and approve a join request within its limit", { timeout: 60000 }, async (t) => {
  const ownerPage = await openPage(t);
  const admin = await openPage(t);
  const applicant = await openPage(t);
  const founder = await openPage(t);
  const registration = newRegistration("join-owner");
  await ownerPage.goto("/sign-up/");
  await ownerPage.getByRole("checkbox", { name: "Request a company creation code" }).check();
  const requestedCompany = ownerPage.getByLabel("New company name:", { exact: true });
  const sendCodeRequest = ownerPage.getByRole("button", { name: "Send code request", exact: true });
  const duplicateWarning = ownerPage.getByText("This company already exists. Send a join request from Create an account.", { exact: true });
  await requestedCompany.fill(" eXAMPLE  LoGISTICS ");
  await duplicateWarning.waitFor();
  assert.equal(await sendCodeRequest.isDisabled(), true);
  await captureEvidence(ownerPage, "88-duplicate-company-code-request");
  await requestedCompany.fill(registration.company);
  await duplicateWarning.waitFor({ state: "hidden" });
  assert.equal(await sendCodeRequest.isEnabled(), true);
  await ownerPage.getByLabel("Desired username:", { exact: true }).fill(registration.username);
  const contactEmail = ownerPage.getByLabel("Contact email:", { exact: true });
  await contactEmail.fill("company-request@gmail.co");
  await sendCodeRequest.click();
  await ownerPage.getByText(/gmail\.co does not accept email/).waitFor();
  await captureEvidence(ownerPage, "97-invalid-contact-domain");
  await contactEmail.fill("company-request@gmail.com");
  assert.equal(await ownerPage.getByLabel("Password:", { exact: true }).isVisible(), false);
  await captureEvidence(ownerPage, "84-request-company-creation-code");
  await sendCodeRequest.click();
  await ownerPage.getByText("Code request sent. Return here with the code the system owner gives you.", { exact: true }).waitFor();

  await signIn(founder, "evidence-system-owner", "Synthetic-browser-test-only-2026");
  await founder.getByRole("link", { name: "Company code requests · 1", exact: true }).waitFor();
  const notifications = founder.locator("[data-notifications-url]");
  const bell = notifications.locator("summary");
  const adminBadge = founder.getByRole("link", { name: "User administration", exact: true }).first()
    .locator("[data-notification-count]");
  await bell.click();
  await notifications.getByRole("button", { name: /New company code request/ }).waitFor();
  assert.equal(await adminBadge.textContent(), "1");
  await captureEvidence(founder, "92-system-unread-notifications");
  await notifications.getByRole("button", { name: /New company code request/ }).click();
  await founder.getByRole("heading", { name: registration.company, exact: true }).waitFor();
  await adminBadge.waitFor({ state: "hidden" });
  await founder.goto("/system/company-codes/");
  const request = founder.getByRole("row").filter({ hasText: registration.username });
  await request.getByText("Awaiting code", { exact: true }).waitFor();
  await captureEvidence(founder, "85-company-code-request-queue");
  await request.getByRole("link", { name: registration.company, exact: true }).click();
  await founder.getByRole("button", { name: "Generate company code", exact: true }).click();
  const creationCode = await founder.getByRole("status").locator("code").textContent();
  await fillRegistration(ownerPage, registration, "", "incorrect-creation-code");
  await ownerPage.getByText(/This company creation code is invalid for this company and username/).waitFor();
  await captureEvidence(ownerPage, "86-invalid-company-creation-code");
  const owner = await register(ownerPage, "join-owner", "", { account: registration, code: creationCode });
  await founder.goto("/system/company-codes/");
  await request.getByText("Company created", { exact: true }).waitFor();
  const companyAdminLink = ownerPage.getByRole("navigation", { name: "Workspace", exact: true })
    .getByRole("link", { name: "Company administration", exact: true });
  await companyAdminLink.click();
  await ownerPage.getByRole("button", { name: "Generate invitation", exact: true }).click();
  const code = await ownerPage.getByRole("status").locator("code").textContent();
  const delegate = await register(admin, "join-admin", code);
  await approveInvited(ownerPage, admin, delegate.username);
  const delegateRow = ownerPage.getByRole("row").filter({ hasText: delegate.username });
  await delegateRow.getByLabel(`Role for ${delegate.username}`).selectOption("admin");
  await delegateRow.getByRole("button", { name: "Save role", exact: true }).click();
  await ownerPage.getByText("Role updated.", { exact: true }).waitFor();
  const originalName = owner.company;
  owner.company = `${originalName} Logistics`;
  await ownerPage.getByLabel("Company name:", { exact: true }).fill(owner.company);
  await ownerPage.getByRole("button", { name: "Save company name", exact: true }).click();
  await ownerPage.getByText("Company name updated.", { exact: true }).waitFor();
  await captureEvidence(ownerPage, "80-company-name-settings");
  await ownerPage.getByRole("link", { name: "Activity history", exact: true }).click();
  await ownerPage.getByText(`${originalName} → ${owner.company}`, { exact: true }).waitFor();
  await captureEvidence(ownerPage, "94-company-activity-history");
  await ownerPage.getByRole("link", { name: "Overview", exact: true }).click();
  const badge = companyAdminLink.locator("[data-notification-count]");
  await badge.waitFor({ state: "hidden" });

  const applicantName = `join-user-${randomBytes(5).toString("hex")}`;
  await applicant.goto("/sign-up/");
  await applicant.getByLabel("Username:", { exact: true }).fill(applicantName);
  await applicant.getByLabel("Password:", { exact: true }).fill("Synthetic-Join-Request-2026");
  await applicant.getByLabel("Password confirmation:", { exact: true }).fill("Synthetic-Join-Request-2026");
  await applicant.getByLabel("Company name:", { exact: true }).fill(owner.company.toUpperCase());
  const confirm = applicant.getByRole("checkbox", { name: "I want to send a request to join this company." });
  await confirm.waitFor();
  await captureEvidence(applicant, "73-existing-company-confirmation");
  await confirm.check();
  const joinUsername = applicant.getByLabel("Username:", { exact: true });
  const sendJoinRequest = applicant.getByRole("button", { name: "Send join request", exact: true });
  const duplicateUsername = applicant.getByText("This username is already in use. Choose another username.", { exact: true });
  await joinUsername.fill("EVIDENCE-SYSTEM-OWNER");
  await duplicateUsername.waitFor();
  assert.equal(await sendJoinRequest.isDisabled(), true);
  await captureEvidence(applicant, "89-duplicate-username-join-request");
  await joinUsername.fill(applicantName);
  await duplicateUsername.waitFor({ state: "hidden" });
  assert.equal(await sendJoinRequest.isEnabled(), true);
  await sendJoinRequest.click();
  await applicant.getByText("In progress", { exact: true }).waitFor();
  await captureEvidence(applicant, "74-join-request-in-progress");
  assert.equal((await applicant.goto("/documents/")).status(), 403);
  await ownerPage.bringToFront();
  await ownerPage.evaluate(() => window.dispatchEvent(new Event("focus")));
  await badge.waitFor({ state: "visible" });
  assert.equal(await badge.textContent(), "1");
  await captureEvidence(ownerPage, "79-company-administration-pending-badge");

  await founder.bringToFront();
  await founder.evaluate(() => window.dispatchEvent(new Event("focus")));
  await adminBadge.waitFor({ state: "visible" });
  assert.equal(await adminBadge.textContent(), "1");
  await founder.goto("/system/users/");
  await bell.click();
  await notifications.getByRole("button", { name: /New join request/ }).waitFor();
  await notifications.getByRole("button", { name: "Mark all as read", exact: true }).click();
  await notifications.getByText("No unread notifications.", { exact: true }).waitFor();
  await adminBadge.waitFor({ state: "hidden" });
  await captureEvidence(founder, "93-system-notifications-marked-read");
  await bell.press("Escape");
  await founder.getByRole("link", { name: /^Join requests/ }).click();
  const pending = founder.getByRole("row").filter({ hasText: applicantName });
  await pending.getByRole("cell", { name: owner.company, exact: true }).waitFor();
  await captureEvidence(founder, "77-system-join-request-company-column");
  await pending.getByRole("link", { name: "Review request", exact: true }).click();
  const joinDetail = founder.getByRole("region", { name: "Join request", exact: true });
  await joinDetail.getByText(/The company owner can review the request/).waitFor();
  assert.equal(await joinDetail.getByRole("button", { name: "Approve request", exact: true }).count(), 0);
  await captureEvidence(founder, "78-system-join-request-review-scope");

  await companyAdminLink.click();
  await ownerPage.getByRole("heading", { name: "Company administration", exact: true }).waitFor();
  await ownerPage.getByRole("link", { name: "Join requests · 1", exact: true }).waitFor();
  const companyNotifications = ownerPage.locator('[data-notifications-url][data-notification-scope="company"]');
  await companyNotifications.locator("summary").click();
  const joinNotification = companyNotifications.getByRole("button", { name: new RegExp(applicantName) });
  await joinNotification.waitFor();
  await captureEvidence(ownerPage, "95-company-join-notification");
  await joinNotification.click();
  await badge.waitFor({ state: "hidden" });
  await ownerPage.getByRole("link", { name: "All join requests", exact: true }).click();
  const approval = ownerPage.getByRole("row").filter({ hasText: applicantName })
    .getByRole("button", { name: "Approve request", exact: true });
  assert.equal(await approval.isEnabled(), false);
  await captureEvidence(ownerPage, "81-company-member-limit-reached");
  await founder.goto("/system/users/");
  await openManagedCompany(founder, owner.company);
  await founder.getByLabel("Maximum members:", { exact: true }).fill("3");
  await founder.getByRole("button", { name: "Save member limit", exact: true }).click();
  await founder.getByText("Member limit updated.", { exact: true }).waitFor();
  await founder.getByRole("link", { name: "Activity history", exact: true }).click();
  await founder.getByText(`${originalName} → ${owner.company}`, { exact: true }).waitFor();
  await founder.getByText("2 → 3", { exact: true }).waitFor();
  await captureEvidence(founder, "82-company-activity-history");
  await ownerPage.reload();
  await admin.goto("/people/");
  await admin.getByRole("link", { name: /^Join requests/ }).click();
  const requestRow = admin.getByRole("row").filter({ hasText: applicantName });
  assert.equal(await requestRow.getByRole("button", { name: "Approve request", exact: true }).count(), 0);
  await captureEvidence(admin, "75-company-admin-join-requests");
  await approval.click();
  await ownerPage.getByText("Join request approved.", { exact: true }).waitFor();
  await badge.waitFor({ state: "hidden" });
  assert.equal((await applicant.goto("/documents/")).status(), 200);
  assert.equal((await admin.goto("/system/users/")).status(), 403);
  await admin.goto("/people/");
  const memberRow = admin.getByRole("row").filter({ hasText: applicantName });
  await memberRow.getByText("Manage access", { exact: true }).click();
  await memberRow.getByLabel("Reason", { exact: true }).fill("Company access review");
  await memberRow.getByRole("button", { name: "Lock account", exact: true }).click();
  await memberRow.getByText("Locked", { exact: true }).waitFor();
  await captureEvidence(admin, "76-company-admin-member-lock");
  await memberRow.getByText("Manage access", { exact: true }).click();
  await memberRow.getByLabel("Reason", { exact: true }).fill("Company access restored");
  await memberRow.getByRole("button", { name: "Unlock account", exact: true }).click();
  await memberRow.getByText("Active", { exact: true }).waitFor();
  await admin.getByRole("link", { name: "Activity history", exact: true }).click();
  await admin.getByLabel("Action", { exact: true }).selectOption("lock");
  await admin.getByRole("button", { name: "Filter", exact: true }).click();
  await admin.getByRole("cell", { name: "Company access review", exact: true }).waitFor();
  await captureEvidence(admin, "96-company-admin-filtered-activity");
});

browserTest("show account roles on desktop and mobile and validate profile and password errors", { timeout: 45000 }, async (t) => {
  const page = await openPage(t);
  const mobile = await openPage(t, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const username = "evidence-system-owner";
  const password = "Synthetic-browser-test-only-2026";
  for (const settings of [page, mobile]) {
    await signIn(settings, username, password);
    await settings.goto("/profile/");
    const account = settings.getByRole("region", { name: username, exact: true });
    for (const text of ["Example Logistics", "Company role", "Owner", "System role", "System owner"]) {
      await account.getByText(text, { exact: true }).waitFor();
    }
    assert.equal(await settings.locator('input[type="password"]').count(), 0);
  }
  assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth), 390);
  await captureEvidence(page, "20-settings-desktop");
  await captureEvidence(mobile, "21-settings-mobile");

  await mobile.getByRole("link", { name: "Change password", exact: true }).click();
  await mobile.getByRole("heading", { name: "Change password", exact: true }).waitFor();
  assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth), 390);
  await captureEvidence(mobile, "29-change-password-mobile");
  await mobile.getByRole("link", { name: "Cancel", exact: true }).click();
  await mobile.getByRole("heading", { name: "Settings", exact: true }).waitFor();

  const profile = page.getByRole("region", { name: "Profile", exact: true });
  const email = profile.locator("#id_email");
  await email.fill("invalid-email");
  assert.equal(await email.evaluate((field) => field.validity.typeMismatch), true);
  await profile.locator("form").evaluate((form) => { form.noValidate = true; });
  await profile.getByRole("button", { name: "Save profile", exact: true }).click();
  await profile.getByText("Enter a valid email address.", { exact: true }).waitFor();
  assert.equal(await email.getAttribute("aria-invalid"), "true");
  await captureEvidence(page, "27-settings-invalid-email");

  await page.getByRole("region", { name: "Security", exact: true }).getByRole("link", { name: "Change password" }).click();
  await page.getByRole("heading", { name: "Change password", exact: true }).waitFor();
  assert.equal(new URL(page.url()).pathname, "/settings/password/");
  await captureEvidence(page, "28-change-password-desktop");
  const credentials = page.getByRole("region", { name: "Change password", exact: true });
  await credentials.locator("#id_old_password").fill("Incorrect-password-2026");
  await credentials.locator("#id_new_password1").fill("Synthetic-new-password-502");
  await credentials.locator("#id_new_password2").fill("Synthetic-new-password-502");
  await credentials.getByRole("button", { name: "Change password", exact: true }).click();
  await credentials.getByText(/Your old password was entered incorrectly/).waitFor();
  assert.equal(await credentials.locator("#id_old_password").getAttribute("aria-invalid"), "true");
  await captureEvidence(page, "22-settings-incorrect-password");

  await credentials.locator("#id_old_password").fill(password);
  await credentials.locator("#id_new_password1").fill("Synthetic-new-password-502");
  await credentials.locator("#id_new_password2").fill("Different-new-password-392");
  await credentials.getByRole("button", { name: "Change password", exact: true }).click();
  await credentials.getByText(/The two password fields didn.t match/).waitFor();
  assert.equal(await credentials.locator("#id_new_password2").getAttribute("aria-invalid"), "true");
  await captureEvidence(page, "26-settings-password-confirmation-error");

  await credentials.getByRole("link", { name: "Cancel", exact: true }).click();
  assert.equal(await email.inputValue(), "alex@example.com");

  const passwordUser = await openPage(t);
  const participant = await register(passwordUser, "password-update");
  await passwordUser.getByRole("link", { name: "Settings", exact: true }).click();
  await passwordUser.getByRole("link", { name: "Change password", exact: true }).click();
  await passwordUser.locator("#id_old_password").fill(participant.password);
  await passwordUser.locator("#id_new_password1").fill("Synthetic-new-password-502");
  await passwordUser.locator("#id_new_password2").fill("Synthetic-new-password-502");
  await passwordUser.getByRole("button", { name: "Change password", exact: true }).click();
  await passwordUser.getByText("Password updated.", { exact: true }).waitFor();
  assert.equal(new URL(passwordUser.url()).pathname, "/profile/");
  assert.equal(await passwordUser.locator('input[type="password"]').count(), 0);
});

browserTest("explain denied access and return a standard user to Settings", { timeout: 25000 }, async (t) => {
  const page = await openPage(t);
  await signIn(page, "evidence-standard-user", "Synthetic-browser-test-only-2026");
  assert.equal((await page.goto("/system/users/")).status(), 403);
  await page.getByRole("heading", { name: "Access denied", exact: true }).waitFor();
  await page.getByText("Only the system owner and system admins can open user administration.", { exact: true }).waitFor();
  await captureEvidence(page, "23-user-administration-access-denied");
  await page.getByRole("link", { name: "Back to settings", exact: true }).click();
  await page.getByRole("heading", { name: "Settings", exact: true }).waitFor();
  await page.getByRole("region", { name: "evidence-standard-user", exact: true }).getByText("User", { exact: true }).waitFor();
});

browserTest("lock one company member, archive the workspace, and restore access and records", { timeout: 45000 }, async (t) => {
  const founder = await openPage(t);
  const companyOwner = await openPage(t);
  const colleague = await openPage(t);
  const owner = await register(companyOwner, "archive-owner");
  await upload(companyOwner, [sampleXml]);
  const batch = new URL(companyOwner.url()).pathname;
  await companyOwner.getByRole("link", { name: "Company administration", exact: true }).click();
  await companyOwner.getByLabel("Role:", { exact: true }).selectOption("processor");
  await companyOwner.getByRole("button", { name: "Generate invitation", exact: true }).click();
  const code = await companyOwner.getByRole("status").locator("code").textContent();
  const member = await register(colleague, "archive-processor", code);
  await approveInvited(companyOwner, colleague, member.username);

  await signIn(founder, "evidence-system-owner", "Synthetic-browser-test-only-2026");
  await openManagedCompany(founder, "Example Logistics");
  await founder.getByText("You cannot archive a company you belong to.", { exact: true }).waitFor();
  assert.equal(await founder.getByRole("button", { name: "Archive company", exact: true }).count(), 0);
  await captureEvidence(founder, "35-own-workspace-archive-protection");
  await founder.getByRole("link", { name: "User administration", exact: true }).first().click();
  await openManagedCompany(founder, owner.company);
  const company = new URL(founder.url()).pathname;
  await founder.getByRole("link", { name: member.username, exact: true }).click();
  await founder.getByLabel("Reason").fill("Individual access review");
  await founder.getByRole("button", { name: "Lock account", exact: true }).click();
  await founder.getByRole("button", { name: "Unlock account", exact: true }).waitFor();
  assert.equal((await companyOwner.goto(batch)).status(), 200);
  await captureEvidence(founder, "30-company-member-lock");

  await founder.goto(company);
  await founder.getByLabel("Maximum members:", { exact: true }).fill("1");
  await founder.getByRole("button", { name: "Save member limit", exact: true }).click();
  await founder.getByText(/Set the limit to at least 2/).waitFor();
  await captureEvidence(founder, "31-company-archive-controls");
  await founder.getByLabel("Reason").fill("Contract ended");
  await founder.getByRole("checkbox", { name: "I confirm all members will lose access to this workspace." }).check();
  await founder.getByRole("button", { name: "Archive company", exact: true }).click();
  await founder.getByText("Company archived.", { exact: true }).waitFor();
  await founder.getByRole("row").filter({ hasText: owner.username }).getByText("Locked by company archive", { exact: true }).waitFor();
  await captureEvidence(founder, "32-company-archived");
  for (const account of [owner, member]) {
    await founder.goto(company);
    await founder.getByRole("link", { name: account.username, exact: true }).click();
    await founder.getByText("Restore this company before changing the account status.", { exact: true }).waitFor();
    assert.equal(await founder.getByRole("button", { name: /^(Lock|Unlock) account$/ }).count(), 0);
    assert.equal(await founder.getByLabel("Reason", { exact: true }).count(), 0);
    if (account === owner) {
      await founder.getByText("Locked by company archive", { exact: true }).waitFor();
      await captureEvidence(founder, "68-archived-account-status-controls");
    }
    await founder.getByRole("link", { name: "Manage company", exact: true }).click();
    assert.equal(new URL(founder.url()).pathname, company);
  }
  await companyOwner.goto(batch);
  await companyOwner.getByRole("heading", { name: "Sign in", exact: true }).waitFor();
  await signIn(companyOwner, owner.username, owner.password);
  await companyOwner.getByText(/This company workspace is archived/).waitFor();
  await captureEvidence(companyOwner, "33-archived-workspace-login-blocked");

  const restoreButton = founder.getByRole("button", { name: "Restore company", exact: true });
  await founder.getByText("Increase the member limit from 1 to at least 2 before restoring this company.", { exact: true }).waitFor();
  await founder.getByText(/After restoration, 1 account will have workspace access/).waitFor();
  assert.equal(await restoreButton.isDisabled(), true);
  await captureEvidence(founder, "83-restore-company-limit-warning");
  await founder.getByRole("link", { name: "Update member limit", exact: true }).click();
  assert.equal(new URL(founder.url()).hash, "#id_max_members");
  await founder.getByLabel("Maximum members:", { exact: true }).fill("2");
  await founder.getByRole("button", { name: "Save member limit", exact: true }).click();
  await founder.getByText("Member limit updated.", { exact: true }).waitFor();
  assert.equal(await restoreButton.isEnabled(), true);
  await founder.getByLabel("Reason").fill("Contract renewed");
  await restoreButton.click();
  await founder.getByText("Company restored.", { exact: true }).waitFor();
  const memberRow = founder.getByRole("row").filter({ hasText: member.username });
  await memberRow.getByText("Locked", { exact: true }).waitFor();
  await memberRow.getByRole("link", { name: member.username, exact: true }).click();
  await founder.getByRole("button", { name: "Unlock account", exact: true }).waitFor();
  await founder.getByLabel("Reason").fill("Access approved");
  await founder.getByRole("button", { name: "Unlock account", exact: true }).click();
  await founder.getByRole("button", { name: "Lock account", exact: true }).waitFor();
  await captureEvidence(founder, "69-restored-company-account-controls");
  await signIn(companyOwner, owner.username, owner.password);
  assert.equal((await companyOwner.goto(batch)).status(), 200);
  await companyOwner.getByRole("link", { name: "example-invoice.xml", exact: true }).waitFor();
  await founder.getByRole("link", { name: "Audit log", exact: true }).click();
  await founder.getByRole("cell", { name: "Archived company", exact: true }).waitFor();
  await founder.getByRole("cell", { name: "Restored company", exact: true }).waitFor();
  await captureEvidence(founder, "34-company-archive-audit");

  await founder.goto(company);
  await founder.getByLabel("Reason").fill("End of synthetic workspace");
  await founder.getByRole("checkbox", { name: "I confirm all members will lose access to this workspace." }).check();
  await founder.getByRole("button", { name: "Archive company", exact: true }).click();
  await founder.getByRole("link", { name: "Review company removal", exact: true }).click();
  assert.equal(await founder.getByRole("button", { name: "Remove company permanently" }).count(), 0);
  await captureEvidence(founder, "61-company-removal-backup");
  await founder.getByRole("checkbox", { name: "I confirm that I have backed up the company data." }).check();
  await founder.getByRole("button", { name: "Continue", exact: true }).click();
  await founder.getByRole("checkbox", { name: "I confirm that I want to permanently remove this company." }).check();
  await captureEvidence(founder, "62-company-removal-confirmation");
  await founder.getByRole("button", { name: "Remove company permanently", exact: true }).click();
  await founder.getByText("Company removed permanently.", { exact: true }).waitFor();
  await founder.getByRole("link", { name: /^Unassigned accounts/ }).click();
  await assertSortCycle(founder, "Username", "username", { company: "unassigned" });
  assert.equal((await founder.goto(company)).status(), 404);
});

browserTest("confirm or cancel cleanup of a mistaken upload, batch, and saved workbook", { timeout: 45000 }, async (t) => {
  const page = await openPage(t);
  await register(page, "cleanup");
  await upload(page, [
    { name: path.basename(sampleXml), mimeType: "application/xml", buffer: await fs.readFile(sampleXml) },
    { name: "wrong-import.xml", mimeType: "application/xml", buffer: Buffer.from("<broken") },
  ]);
  await page.getByLabel(/Export only the 1 ready invoice/).check();
  const saved = await download(page, page.getByRole("button", { name: "Download partial Excel", exact: true }));
  assert.ok(saved.bytes.length > 0);
  const batch = new URL(page.url()).pathname;
  const wrongFile = page.getByRole("row").filter({ hasText: "wrong-import.xml" });
  assert.equal(await wrongFile.getByRole("link", { name: "Delete document", exact: true }).count(), 0);
  await wrongFile.getByRole("button", { name: "More actions", exact: true }).click();
  await wrongFile.getByRole("link", { name: "Download original", exact: true }).waitFor();
  await captureEvidence(page, "40-document-actions-menu");
  await wrongFile.getByRole("link", { name: "View related batches", exact: true }).click();
  const linked = page.getByRole("region", { name: "Related batches", exact: true });
  assert.equal(await linked.getByRole("link").getAttribute("href"), batch);
  await page.goto(batch);
  await wrongFile.getByRole("button", { name: "More actions", exact: true }).click();
  await wrongFile.getByRole("link", { name: "Delete document", exact: true }).click();
  await page.getByRole("heading", { name: "Delete document", exact: true }).waitFor();
  const affected = page.getByRole("region", { name: "Affected batches", exact: true });
  assert.equal(await affected.getByRole("link").getAttribute("href"), batch);
  await captureEvidence(page, "36-delete-document-confirmation");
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
  await captureEvidence(page, "37-delete-document-batch-exclusion");

  await page.getByRole("link", { name: "History", exact: true }).click();
  const batchHistory = page.getByRole("region", { name: "Uploaded batches", exact: true });
  const excelHistory = page.getByRole("region", { name: "Excel exports", exact: true });
  await batchHistory.getByRole("link", { name: "View results", exact: true }).waitFor();
  assert.equal(await page.getByRole("link", { name: "Delete batch", exact: true }).count(), 0);
  await captureEvidence(page, "41-history-primary-actions");
  await batchHistory.getByRole("button", { name: "More actions", exact: true }).click();
  await batchHistory.getByRole("link", { name: "View calculations", exact: true }).waitFor();
  await captureEvidence(page, "42-history-batch-menu");
  await page.getByRole("link", { name: "Delete batch", exact: true }).click();
  await page.getByLabel("Also delete the documents listed below", { exact: true }).check();
  await captureEvidence(page, "38-delete-batch-confirmation");
  await page.getByLabel("I confirm this deletion.", { exact: true }).check();
  await page.getByRole("button", { name: "Delete batch", exact: true }).click();
  await page.getByText("Batch deleted.", { exact: true }).waitFor();
  await page.getByText("No batches yet.", { exact: true }).waitFor();
  await page.getByRole("link", { name: /^Excel exports/ }).click();
  const retained = await download(page, page.getByRole("link", { name: "Download Excel", exact: true }));
  assert.deepEqual(retained.bytes, saved.bytes);

  await excelHistory.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("link", { name: "Delete Excel export", exact: true }).click();
  await page.getByLabel("I confirm this deletion.", { exact: true }).check();
  await page.getByRole("button", { name: "Delete Excel export", exact: true }).click();
  await page.getByText("Excel export deleted.", { exact: true }).waitFor();
  await page.getByText("Excel downloads will appear here.", { exact: true }).waitFor();
  await captureEvidence(page, "39-cleaned-import-history");
});

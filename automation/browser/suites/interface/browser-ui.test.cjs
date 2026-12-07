const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { register } = require("../../support/accounts.cjs");
const { download, sampleXml, upload } = require("../../support/invoices.cjs");

browserTest("UI-01", "Mobile workspace controls", async (t) => {
  const page = await openPage(t, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await register(page, "mobile");
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await page.getByRole("link", { name: "Documents", exact: true }).click();
  await page.getByRole("heading", { name: "Invoice files", exact: true }).waitFor();
  assert.equal(await page.getByRole("link", { name: "Documents", exact: true }).getAttribute("aria-current"), "page");
  await page.getByRole("button", { name: "Process files", exact: true }).waitFor();
  await captureEvidence(page, "mobile-documents");
  await upload(page, [sampleXml]);
  await page.getByRole("link", { name: "View calculations", exact: true }).click();
  await page.getByRole("navigation", { name: "Calculation report sections" }).getByRole("link", { name: "By supplier" }).click();
  await page.getByRole("heading", { name: "By supplier", exact: true }).waitFor();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await captureEvidence(page, "accounting-suppliers-mobile");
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
  await captureEvidence(page, "history-actions-mobile");
  await page.keyboard.press("Escape");
  await calculations.waitFor({ state: "hidden" });
});


browserTest("UI-02", "Recent uploads layout and keyboard", async (t) => {
  const page = await openPage(t, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await register(page, "mobile");
  await upload(page, [sampleXml]);
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  const recent = page.getByRole("region", { name: "Recent uploads", exact: true });
  const recentBatches = recent.locator(".batch-link");
  await recentBatches.waitFor({ state: "hidden" });
  await recent.getByRole("link", { name: "View history", exact: true }).waitFor();
  await captureEvidence(page, "recent-uploads-collapsed");
  await recent.locator("summary").press("Enter");
  await recentBatches.waitFor();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await captureEvidence(page, "recent-uploads-expanded");
  await recent.locator("summary").press("Enter");
  await recentBatches.waitFor({ state: "hidden" });
});


browserTest("UI-03", "Dark theme and navigation", async (t) => {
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
  await captureEvidence(page, "dark-mode-utilities");
  await upload(page, [sampleXml]);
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
  await captureEvidence(page, "dark-mode-history");
  await calculations.click();
  const reports = page.getByRole("navigation", { name: "Calculation report sections" });
  await reports.getByRole("link", { name: "By supplier", exact: true }).click();
  assert.equal(await reports.getByRole("link", { name: "By supplier", exact: true }).getAttribute("aria-current"), "page");
  await captureEvidence(page, "dark-mode-calculation-navigation");

  await page.getByRole("link", { name: "Utilities", exact: true }).click();
  await page.getByRole("button", { name: "Light", exact: true }).click();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "light");
  assert.equal(await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor), lightBackground);
});


browserTest("UI-04", "Desktop recent uploads layout", async (t) => {
  const page = await openPage(t);
  await register(page, "appearance");
  await page.getByRole("link", { name: "Utilities", exact: true }).click();
  await page.getByRole("button", { name: "Dark", exact: true }).click();
  for (let batch = 0; batch < 4; batch++) {
    await upload(page, [sampleXml]);
  }
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  const uploadPanel = page.getByRole("region", { name: "Upload invoices", exact: true });
  const recent = page.getByRole("region", { name: "Recent uploads", exact: true });
  const documents = page.getByRole("region", { name: "Documents", exact: true });
  const documentsTop = () => documents.evaluate((section) => section.getBoundingClientRect().top + window.scrollY);
  const uploadBounds = await uploadPanel.boundingBox();
  const recentBounds = await recent.boundingBox();
  const collapsedDocuments = await documents.boundingBox();
  const collapsedTop = await documentsTop();
  assert.equal(recentBounds.x, uploadBounds.x);
  assert.equal(recentBounds.width, uploadBounds.width);
  assert.ok(recentBounds.y >= uploadBounds.y + uploadBounds.height);
  const collapsedGap = collapsedDocuments.y - recentBounds.y - recentBounds.height;
  assert.ok(collapsedGap >= 0 && collapsedGap < 28);
  await captureEvidence(page, "collapsed");
  await recent.locator("summary").click();
  const recentLinks = recent.locator(".batch-link");
  await recentLinks.first().waitFor();
  assert.equal(await recentLinks.count(), 4);
  const positions = await recentLinks.evaluateAll((links) => links.map((link) => link.getBoundingClientRect().top));
  assert.ok(positions.every((top) => top === positions[0]));
  assert.ok((await documentsTop()) > collapsedTop);
  await captureEvidence(page, "expanded");
  await recent.locator("summary").click();
  await recentLinks.first().waitFor({ state: "hidden" });
  assert.equal(await documentsTop(), collapsedTop);
});


browserTest("UI-05", "Login language preserves redirect", async (t) => {
  const page = await openPage(t, { viewport: { width: 390, height: 844 } });
  await page.goto("/login/?next=/utilities/");
  await page.getByLabel("Interface language").selectOption("vi");
  await page.getByRole("button", { name: "Apply language", exact: true }).click();
  await page.getByRole("heading", { name: "Đăng nhập", exact: true }).waitFor();
  assert.equal(new URL(page.url()).searchParams.get("next"), "/utilities/");
  await page.getByLabel("Ngôn ngữ giao diện").selectOption("en");
  await page.getByRole("button", { name: "Áp dụng", exact: true }).click();
  await page.getByRole("heading", { name: "Sign in", exact: true }).waitFor();
  await captureEvidence(page, "language-restored");
});


browserTest("UI-06", "Vietnamese user guide", async (t) => {
  const page = await openPage(t, { viewport: { width: 390, height: 844 } });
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
  const excelSection = guide.locator("summary").filter({ hasText: /^Nhập sổ hóa đơn Excel$/ });
  const periodSection = guide.locator("summary").filter({ hasText: /^Tổng hợp hóa đơn theo kỳ$/ });
  const historySection = guide.locator("summary").filter({ hasText: /^Tìm lại kết quả trong Lịch sử$/ });
  const cleanupSection = guide.locator("summary").filter({ hasText: /^Dọn dữ liệu nhập nhầm$/ });
  const xmlLink = guide.getByRole("link", { name: "Tải XML mẫu", exact: true });
  await excelSection.waitFor({ state: "visible" });
  await periodSection.waitFor({ state: "visible" });
  assert.equal(await openSections.count(), 0);
  await xmlLink.waitFor({ state: "hidden" });
  await captureEvidence(page, "vietnamese-guide-collapsed");

  await excelSection.click();
  await guide.getByRole("link", { name: "Nhập sổ hóa đơn Excel", exact: true }).waitFor();
  await periodSection.click();
  await guide.getByRole("link", { name: "Tổng hợp hóa đơn", exact: true }).waitFor();
  await captureEvidence(page, "vietnamese-guide-period");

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
  await captureEvidence(page, "vietnamese-guide-cleanup");

  await uploadSection.click();
  await xmlLink.waitFor();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await captureEvidence(page, "vietnamese-guide-open");
  const xml = await download(page, xmlLink);
  assert.equal(xml.name, "example-invoice.xml");
  assert.deepEqual(xml.bytes, await fs.readFile(sampleXml));
});


browserTest("UI-07", "Localized invoice totals", async (t) => {
  const page = await openPage(t, { viewport: { width: 390, height: 844 } });
  await register(page, "bilingual");
  await page.getByRole("link", { name: "Utilities", exact: true }).click();
  await page.getByRole("heading", { name: "User guide", exact: true }).waitFor();
  await page.getByLabel("Interface language").selectOption("vi");
  await page.getByRole("button", { name: "Apply language", exact: true }).click();
  await page.getByRole("heading", { name: "Hướng dẫn sử dụng", exact: true }).waitFor();
  const xml = { name: "example-invoice.xml", bytes: await fs.readFile(sampleXml) };
  await page.locator("summary").filter({ hasText: /^Tải hóa đơn lên$/ }).click();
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
  await captureEvidence(page, "currency-summary");
  await page.getByRole("link", { name: "Tiện ích", exact: true }).click();
  assert.equal(await page.getByLabel("Ngôn ngữ giao diện").inputValue(), "vi");
  await page.getByLabel("Ngôn ngữ giao diện").selectOption("en");
  await page.getByRole("button", { name: "Áp dụng", exact: true }).click();
  await page.getByRole("heading", { name: "User guide", exact: true }).waitFor();
  assert.equal(await page.locator("html").getAttribute("lang"), "en");
});

const assert = require("node:assert/strict");
const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { SEEDED_PASSWORD, SYSTEM_OWNER, assertCodeCopy, fillRegistration, newRegistration, signIn } = require("../../support/accounts.cjs");

async function openCodeRequest(t) {
  const page = await openPage(t);
  await page.goto("/sign-up/");
  await showCodeRequest(page);
  return page;
}

async function showCodeRequest(page) {
  await page.getByRole("link", { name: "Request a company creation code", exact: true }).click();
  await page.waitForURL(/\/sign-up\/\?request_code=1$/);
  await page.getByRole("heading", { name: "Request a company creation code", exact: true }).waitFor();
}

async function sendRequest(page, registration, email) {
  await page.getByLabel("New company name:", { exact: true }).fill(registration.company);
  await page.getByLabel("Desired username:", { exact: true }).fill(registration.username);
  await page.getByLabel("Contact email:", { exact: true }).fill(email);
  await page.getByRole("button", { name: "Send code request", exact: true }).click();
}

browserTest("PRV-01", "Reject duplicate company code request", async (t) => {
  const ownerPage = await openCodeRequest(t);
  const registration = newRegistration("duplicate-name");
  const requestedCompany = ownerPage.getByLabel("New company name:", { exact: true });
  const sendCodeRequest = ownerPage.getByRole("button", { name: "Send code request", exact: true });
  const duplicateWarning = ownerPage.getByText("This company already exists. Send a join request from Create an account.", { exact: true });
  await requestedCompany.fill(" eXAMPLE  LoGISTICS ");
  await duplicateWarning.waitFor();
  assert.equal(await sendCodeRequest.isDisabled(), true);
  await captureEvidence(ownerPage, "duplicate-company-code-request");
  await requestedCompany.fill(registration.company);
  await duplicateWarning.waitFor({ state: "hidden" });
  assert.equal(await sendCodeRequest.isEnabled(), true);
});


browserTest("PRV-02", "Reject invalid contact domain", async (t) => {
  const ownerPage = await openCodeRequest(t);
  const registration = newRegistration("contact-domain");
  await sendRequest(ownerPage, registration, "company-request@gmail.co");
  await ownerPage.getByText(/gmail\.co does not accept email/).waitFor();
  await captureEvidence(ownerPage, "invalid-contact-domain");
});


browserTest("PRV-03", "Issue and redeem a creation code", async (t) => {
  const ownerPage = await openCodeRequest(t);
  const founder = await openPage(t);
  const registration = newRegistration("provision-owner");
  assert.equal(await ownerPage.getByLabel("Password:", { exact: true }).isVisible(), false);
  await sendRequest(ownerPage, registration, "company-request@gmail.com");
  await ownerPage.getByText("Code request sent. Return here with the code the system owner gives you.", { exact: true }).waitFor();
  await showCodeRequest(ownerPage);
  assert.equal(await ownerPage.getByLabel("New company name:", { exact: true }).inputValue(), "");
  await signIn(founder, SYSTEM_OWNER, SEEDED_PASSWORD);
  await founder.getByRole("link", { name: "Company code requests · 1", exact: true }).waitFor();
  const notifications = founder.locator("[data-notifications-url]");
  const bell = notifications.locator("summary");
  const adminBadge = founder.getByRole("link", { name: "User administration", exact: true }).first()
    .locator("[data-notification-count]");
  await bell.click();
  await notifications.getByRole("button", { name: /New company code request/ }).waitFor();
  assert.equal(await adminBadge.textContent(), "1");
  await captureEvidence(founder, "system-unread-notifications");
  await notifications.getByRole("button", { name: /New company code request/ }).click();
  await founder.getByRole("heading", { name: registration.company, exact: true }).waitFor();
  await adminBadge.waitFor({ state: "hidden" });
  await founder.goto("/system/company-codes/");
  const request = founder.getByRole("row").filter({ hasText: registration.username });
  await request.getByText("Awaiting code", { exact: true }).waitFor();
  await captureEvidence(founder, "company-code-request-queue");
  await request.getByRole("link", { name: registration.company, exact: true }).click();
  await founder.getByRole("button", { name: "Generate company code", exact: true }).click();
  const creationCode = await founder.getByRole("status").locator("code").textContent();
  await assertCodeCopy(founder, creationCode);
  await captureEvidence(founder, "copied-company-code");
  await fillRegistration(ownerPage, registration, "", "incorrect-creation-code");
  await ownerPage.getByText(/This company creation code is invalid for this company and username/).waitFor();
  await captureEvidence(ownerPage, "invalid-company-creation-code");
  await fillRegistration(ownerPage, registration, "", creationCode);
  await ownerPage.getByText("Company and owner account created successfully. Sign in to open your workspace.", { exact: true }).waitFor();
  await captureEvidence(ownerPage, "creation-success");
  await signIn(ownerPage, registration.username, registration.password);
  await ownerPage.getByRole("heading", { name: "Supplier invoices", exact: true }).waitFor();
  await founder.goto("/system/company-codes/");
  await request.getByText("Company created", { exact: true }).waitFor();
});


browserTest("PRV-04", "Reopen the creation code form", async (t) => {
  const page = await openPage(t);
  const registration = page.getByRole("heading", { name: "Create an account", exact: true });
  const requestForm = page.getByLabel("New company name:", { exact: true });
  await page.goto("/login/");
  await page.getByRole("link", { name: "Create an account", exact: true }).click();
  await registration.waitFor();
  await captureEvidence(page, "registration-desktop");

  await showCodeRequest(page);
  await requestForm.waitFor();
  await page.getByRole("link", { name: "Back to registration", exact: true }).click();
  await registration.waitFor();
  await requestForm.waitFor({ state: "detached" });

  await showCodeRequest(page);
  await page.reload();
  await requestForm.waitFor();
  await page.goBack();
  await registration.waitFor();
  await page.goForward();
  await requestForm.waitFor();
  assert.equal(await page.getByLabel("Password:", { exact: true }).count(), 0);
  await captureEvidence(page, "reopened-request");
});


browserTest("PRV-05", "Open code request without JavaScript", async (t) => {
  const width = 390;
  const page = await openPage(t, { javaScriptEnabled: false, viewport: { width, height: 844 } });
  await page.goto("/login/");
  const baseURL = new URL("/", page.url()).href;
  await page.context().addCookies([{ name: "smartledger_theme", value: "dark", url: baseURL }]);
  await page.getByRole("link", { name: "Create an account", exact: true }).click();
  await showCodeRequest(page);

  const send = page.getByRole("button", { name: "Send code request", exact: true });
  await send.waitFor();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
  const bounds = await send.boundingBox();
  assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width);
  await captureEvidence(page, "mobile-dark-request");
  await page.getByRole("link", { name: "Back to registration", exact: true }).click();
  await page.getByRole("heading", { name: "Create an account", exact: true }).waitFor();
});

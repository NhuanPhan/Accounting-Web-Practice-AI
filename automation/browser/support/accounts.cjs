const assert = require("node:assert/strict");
const { randomBytes } = require("node:crypto");

const SYSTEM_OWNER = "evidence-system-owner";
const STANDARD_USER = "evidence-standard-user";
const SEEDED_PASSWORD = "Synthetic-browser-test-only-2026";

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
  if (invite) {
    await page.getByLabel("Invitation code:", { exact: true }).fill(invite);
    await page.getByText(/^Invitation for .+ The company owner will review your request\.$/).waitFor();
    const invitedCompany = page.getByLabel("Company name:", { exact: true });
    assert.equal(await invitedCompany.getAttribute("readonly"), "");
    assert.notEqual(await invitedCompany.inputValue(), "");
  } else {
    await page.getByLabel("Company name:", { exact: true }).fill(company);
    await page.getByText("I already have a company creation code", { exact: true }).click();
    await page.getByLabel("Company creation code:", { exact: true }).fill(creationCode);
  }
  await page.getByLabel("Username:", { exact: true }).fill(username);
  await page.getByLabel("Password:", { exact: true }).fill(password);
  await page.getByLabel("Password confirmation:", { exact: true }).fill(password);
  await page.getByRole("button", { name: invite ? "Send join request" : "Create account", exact: true }).click();
}

async function register(page, prefix, invite = "", { account = newRegistration(prefix), code = "" } = {}) {
  await fillRegistration(page, account, invite, invite ? "" : code || `synthetic-browser-company-${++creationCodeIndex}`);
  if (!invite) {
    await page.getByText("Company and owner account created successfully. Sign in to open your workspace.", { exact: true }).waitFor();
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

async function generateInvitation(page, role) {
  await page.goto("/people/");
  if (role) await page.getByLabel("Role:", { exact: true }).selectOption(role);
  await page.getByRole("button", { name: "Generate invitation", exact: true }).click();
  return page.getByRole("status").locator("code").textContent();
}

async function inviteMember(owner, member, prefix, role) {
  const code = await generateInvitation(owner, role);
  const account = await register(member, prefix, code);
  await approveInvited(owner, member, account.username);
  return account;
}

async function assertCodeCopy(page, code) {
  await page.evaluate(() => {
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: async text => { window.copiedCode = text; } },
      configurable: true,
    });
  });
  await page.getByRole("button", { name: "Copy code", exact: true }).click();
  await page.getByText("Code copied.", { exact: true }).waitFor();
  assert.equal(await page.evaluate(() => window.copiedCode), code);
}

module.exports = {
  STANDARD_USER, SYSTEM_OWNER, SEEDED_PASSWORD, approveInvited, assertCodeCopy, fillRegistration,
  generateInvitation, inviteMember, newRegistration, openManagedCompany, register, signIn,
};

const assert = require("node:assert/strict");
const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { SEEDED_PASSWORD, STANDARD_USER, SYSTEM_OWNER, inviteMember, openManagedCompany, register, signIn } = require("../../support/accounts.cjs");
const { sampleXml, upload } = require("../../support/invoices.cjs");
const { assertSortCycle } = require("../../support/tables.cjs");

async function signInAsFounder(t) {
  const founder = await openPage(t);
  await signIn(founder, SYSTEM_OWNER, SEEDED_PASSWORD);
  await founder.getByRole("heading", { name: "User administration", exact: true }).waitFor();
  return founder;
}

async function grantSystemAdmin(t, founder) {
  const admin = await openPage(t);
  const colleague = await register(admin, "system-admin");
  await founder.goto("/system/users/");
  await openManagedCompany(founder, colleague.company);
  await founder.getByRole("link", { name: colleague.username, exact: true }).click();
  await founder.getByRole("button", { name: "Grant system admin access", exact: true }).click();
  await founder.getByRole("button", { name: "Revoke system admin access", exact: true }).waitFor();
  return { admin, colleague };
}

async function openStandardAccount(admin) {
  await admin.goto("/system/users/");
  await openManagedCompany(admin, "Example Logistics");
  await admin.getByRole("link", { name: STANDARD_USER, exact: true }).click();
}

async function archiveCompany(founder, reason) {
  await founder.getByLabel("Reason").fill(reason);
  await founder.getByRole("checkbox", { name: "I confirm all members will lose access to this workspace." }).check();
  await founder.getByRole("button", { name: "Archive company", exact: true }).click();
  await founder.getByText("Company archived.", { exact: true }).waitFor();
}

browserTest("SYS-01", "Grant and revoke system admin", async (t) => {
  const founder = await signInAsFounder(t);
  const { admin, colleague } = await grantSystemAdmin(t, founder);
  await founder.getByRole("link", { name: "User administration", exact: true }).first().click();
  await openManagedCompany(founder, colleague.company);
  await founder.getByRole("row").filter({ hasText: colleague.username }).getByText("System admin", { exact: true }).waitFor();
  await captureEvidence(founder, "system-user-administration");
  await founder.getByRole("link", { name: colleague.username, exact: true }).click();
  await founder.getByRole("button", { name: "Revoke system admin access", exact: true }).click();
  await founder.getByRole("button", { name: "Grant system admin access", exact: true }).waitFor();
  assert.equal((await admin.goto("/system/users/")).status(), 403);
  await founder.getByRole("link", { name: "Audit log", exact: true }).click();
  for (const activity of ["Granted admin", "Revoked admin"]) {
    await founder.getByRole("cell", { name: activity, exact: true }).waitFor();
  }
});


browserTest("SYS-02", "System admin locks and unlocks", async (t) => {
  const founder = await signInAsFounder(t);
  const { admin } = await grantSystemAdmin(t, founder);
  const participant = await openPage(t);
  await signIn(participant, STANDARD_USER, SEEDED_PASSWORD);
  await participant.getByRole("heading", { name: "Supplier invoices", exact: true }).waitFor();
  await openStandardAccount(admin);
  assert.equal(await admin.getByRole("button", { name: "Grant system admin access", exact: true }).count(), 0);
  await admin.getByLabel("Reason", { exact: true }).fill("   ");
  await admin.getByRole("button", { name: "Lock account", exact: true }).click();
  const lockError = admin.getByRole("alert");
  await lockError.waitFor();
  assert.equal((await lockError.textContent()).trim(), "Enter a reason for changing the account status.");
  await captureEvidence(admin, "account-lock-reason-error");
  await admin.getByLabel("Reason", { exact: true }).fill("Scheduled access review");
  await admin.getByRole("button", { name: "Lock account", exact: true }).click();
  await admin.getByRole("button", { name: "Unlock account", exact: true }).waitFor();
  await captureEvidence(admin, "locked-user-account");
  const lockedLogin = await openPage(t);
  await signIn(lockedLogin, STANDARD_USER, SEEDED_PASSWORD);
  await lockedLogin.getByText(/Please enter a correct username and password/).waitFor();
  assert.equal(new URL(lockedLogin.url()).pathname, "/login/");
  await captureEvidence(lockedLogin, "locked-account-login-error");
  await admin.getByLabel("Reason", { exact: true }).fill("Access review complete");
  await admin.getByRole("button", { name: "Unlock account", exact: true }).click();
  await admin.getByRole("button", { name: "Lock account", exact: true }).waitFor();
  await participant.reload();
  await participant.getByRole("button", { name: "Sign in", exact: true }).waitFor();
  await founder.getByRole("link", { name: "Audit log", exact: true }).click();
  for (const activity of ["Locked account", "Unlocked account"]) {
    await founder.getByRole("cell", { name: activity, exact: true }).waitFor();
  }
});


browserTest("SYS-03", "Company list and audit sorting", async (t) => {
  const founder = await signInAsFounder(t);
  assert.equal(await founder.getByRole("link", { name: "User administration", exact: true })
    .locator("svg.administration-icon").count(), 1);
  await assertSortCycle(founder, "Company owner", "owner");
  await captureEvidence(founder, "company-owner-sort-reset");
  await openManagedCompany(founder, "Example Logistics");
  await assertSortCycle(founder, "Username", "username");
  const { colleague } = await grantSystemAdmin(t, founder);
  await founder.getByRole("button", { name: "Revoke system admin access", exact: true }).click();
  await founder.getByRole("button", { name: "Grant system admin access", exact: true }).waitFor();
  await founder.goto("/system/users/");
  await openManagedCompany(founder, colleague.company);
  assert.equal(await founder.getByRole("link", { name: STANDARD_USER, exact: true }).count(), 0);
  await founder.getByRole("link", { name: "Audit log", exact: true }).click();
  await founder.getByRole("searchbox", { name: "User", exact: true }).fill(SYSTEM_OWNER);
  await founder.getByRole("button", { name: "Filter", exact: true }).click();
  await assertSortCycle(founder, "Date", "date", { user: SYSTEM_OWNER });
  await founder.getByRole("columnheader", { name: "Date", exact: true }).getByRole("link").click();
  await assertSortCycle(founder, "User", "user", { user: SYSTEM_OWNER });
  assert.equal(await founder.getByRole("searchbox", { name: "User", exact: true }).inputValue(), SYSTEM_OWNER);
  await captureEvidence(founder, "audit-sort-reset");
});


browserTest("SYS-04", "Standard user denied system access", async (t) => {
  const page = await openPage(t);
  await signIn(page, STANDARD_USER, SEEDED_PASSWORD);
  assert.equal((await page.goto("/system/users/")).status(), 403);
  await page.getByRole("heading", { name: "Access denied", exact: true }).waitFor();
  await page.getByText("Only the system owner and system admins can open user administration.", { exact: true }).waitFor();
  await captureEvidence(page, "user-administration-access-denied");
  await page.getByRole("link", { name: "Back to settings", exact: true }).click();
  await page.getByRole("heading", { name: "Settings", exact: true }).waitFor();
  await page.getByRole("region", { name: STANDARD_USER, exact: true }).getByText("User", { exact: true }).waitFor();
});


browserTest("SYS-05", "Own workspace archive protection", async (t) => {
  const founder = await signInAsFounder(t);
  await openManagedCompany(founder, "Example Logistics");
  await founder.getByText("You cannot archive a company you belong to.", { exact: true }).waitFor();
  assert.equal(await founder.getByRole("button", { name: "Archive company", exact: true }).count(), 0);
  await captureEvidence(founder, "own-workspace-archive-protection");
});


browserTest("SYS-06", "Archive and restore member access", async (t) => {
  const founder = await signInAsFounder(t);
  const companyOwner = await openPage(t);
  const colleague = await openPage(t);
  const owner = await register(companyOwner, "archive-owner");
  await upload(companyOwner, [sampleXml]);
  const batch = new URL(companyOwner.url()).pathname;
  const member = await inviteMember(companyOwner, colleague, "archive-processor", "processor");
  await openManagedCompany(founder, owner.company);
  const company = new URL(founder.url()).pathname;
  await founder.getByRole("link", { name: member.username, exact: true }).click();
  await founder.getByLabel("Reason").fill("Individual access review");
  await founder.getByRole("button", { name: "Lock account", exact: true }).click();
  await founder.getByRole("button", { name: "Unlock account", exact: true }).waitFor();
  assert.equal((await companyOwner.goto(batch)).status(), 200);
  await captureEvidence(founder, "company-member-lock");

  await founder.goto(company);
  await founder.getByLabel("Maximum members:", { exact: true }).fill("1");
  await founder.getByRole("button", { name: "Save member limit", exact: true }).click();
  await founder.getByText(/Set the limit to at least 2/).waitFor();
  await captureEvidence(founder, "company-archive-controls");
  await archiveCompany(founder, "Contract ended");
  await founder.getByRole("row").filter({ hasText: owner.username }).getByText("Locked by company archive", { exact: true }).waitFor();
  await captureEvidence(founder, "company-archived");
  for (const account of [owner, member]) {
    await founder.goto(company);
    await founder.getByRole("link", { name: account.username, exact: true }).click();
    await founder.getByText("Restore this company before changing the account status.", { exact: true }).waitFor();
    assert.equal(await founder.getByRole("button", { name: /^(Lock|Unlock) account$/ }).count(), 0);
    assert.equal(await founder.getByLabel("Reason", { exact: true }).count(), 0);
    if (account === owner) {
      await founder.getByText("Locked by company archive", { exact: true }).waitFor();
      await captureEvidence(founder, "archived-account-status-controls");
    }
    await founder.getByRole("link", { name: "Manage company", exact: true }).click();
    assert.equal(new URL(founder.url()).pathname, company);
  }
  await companyOwner.goto(batch);
  await companyOwner.getByRole("heading", { name: "Sign in", exact: true }).waitFor();
  await signIn(companyOwner, owner.username, owner.password);
  await companyOwner.getByText(/This company workspace is archived/).waitFor();
  await captureEvidence(companyOwner, "archived-workspace-login-blocked");

  const restoreButton = founder.getByRole("button", { name: "Restore company", exact: true });
  await founder.getByText("Increase the member limit from 1 to at least 2 before restoring this company.", { exact: true }).waitFor();
  await founder.getByText(/After restoration, 1 account will have workspace access/).waitFor();
  assert.equal(await restoreButton.isDisabled(), true);
  await captureEvidence(founder, "restore-company-limit-warning");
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
  await captureEvidence(founder, "restored-company-account-controls");
  await signIn(companyOwner, owner.username, owner.password);
  assert.equal((await companyOwner.goto(batch)).status(), 200);
  await companyOwner.getByRole("link", { name: "example-invoice.xml", exact: true }).waitFor();
  await founder.getByRole("link", { name: "Audit log", exact: true }).click();
  await founder.getByRole("cell", { name: "Archived company", exact: true }).waitFor();
  await founder.getByRole("cell", { name: "Restored company", exact: true }).waitFor();
  await captureEvidence(founder, "company-archive-audit");
});


browserTest("SYS-07", "Archive removal requires backup", async (t) => {
  const founder = await signInAsFounder(t);
  const companyOwner = await openPage(t);
  const owner = await register(companyOwner, "remove-owner");
  await upload(companyOwner, [sampleXml]);
  await openManagedCompany(founder, owner.company);
  const company = new URL(founder.url()).pathname;
  await archiveCompany(founder, "End of synthetic workspace");
  await founder.getByRole("link", { name: "Review company removal", exact: true }).click();
  assert.equal(await founder.getByRole("button", { name: "Remove company permanently" }).count(), 0);
  await captureEvidence(founder, "company-removal-backup");
  await founder.getByRole("checkbox", { name: "I confirm that I have backed up the company data." }).check();
  await founder.getByRole("button", { name: "Continue", exact: true }).click();
  await founder.getByRole("checkbox", { name: "I confirm that I want to permanently remove this company." }).check();
  await captureEvidence(founder, "company-removal-confirmation");
  await founder.getByRole("button", { name: "Remove company permanently", exact: true }).click();
  await founder.getByText("Company removed permanently.", { exact: true }).waitFor();
  await founder.getByRole("link", { name: /^Unassigned accounts/ }).click();
  await assertSortCycle(founder, "Username", "username", { company: "unassigned" });
  assert.equal((await founder.goto(company)).status(), 404);
});

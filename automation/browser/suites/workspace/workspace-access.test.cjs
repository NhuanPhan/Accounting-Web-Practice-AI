const assert = require("node:assert/strict");
const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { SEEDED_PASSWORD, SYSTEM_OWNER, approveInvited, assertCodeCopy, generateInvitation, inviteMember, newRegistration, openManagedCompany, register, signIn } = require("../../support/accounts.cjs");
const { sampleXml, upload } = require("../../support/invoices.cjs");
const { assertSortCycle } = require("../../support/tables.cjs");

async function requestToJoin(applicant, company, { verifyInlineValidation = false } = {}) {
  const account = newRegistration("join-user");
  await applicant.goto("/sign-up/");
  await applicant.getByLabel("Company name:", { exact: true }).fill(company.toUpperCase());
  const confirm = applicant.getByRole("checkbox", { name: "I want to send a request to join this company." });
  await confirm.waitFor();
  if (verifyInlineValidation) {
    assert.equal(await applicant.getByLabel("Username:", { exact: true }).inputValue(), "");
    assert.equal(await applicant.getByLabel("Password:", { exact: true }).inputValue(), "");
    await captureEvidence(applicant, "existing-company-before-credentials");
  }
  await applicant.getByLabel("Password:", { exact: true }).fill(account.password);
  await applicant.getByLabel("Password confirmation:", { exact: true }).fill(account.password);
  await confirm.check();
  const joinUsername = applicant.getByLabel("Username:", { exact: true });
  const sendJoinRequest = applicant.getByRole("button", { name: "Send join request", exact: true });
  if (verifyInlineValidation) {
    const duplicateUsername = applicant.getByText("This username is already in use. Choose another username.", { exact: true });
    await joinUsername.fill(SYSTEM_OWNER.toUpperCase());
    await duplicateUsername.waitFor();
    assert.equal(await sendJoinRequest.isDisabled(), true);
    await captureEvidence(applicant, "duplicate-username");
    await joinUsername.fill(account.username);
    await duplicateUsername.waitFor({ state: "hidden" });
    assert.equal(await sendJoinRequest.isEnabled(), true);
  } else {
    await joinUsername.fill(account.username);
  }
  await sendJoinRequest.click();
  await applicant.getByText("In progress", { exact: true }).waitFor();
  return account.username;
}

async function registerCompanyAdmin(owner, admin) {
  const delegate = await inviteMember(owner, admin, "company-admin");
  const row = owner.getByRole("row").filter({ hasText: delegate.username });
  await row.getByLabel(`Role for ${delegate.username}`).selectOption("admin");
  await row.getByRole("button", { name: "Save role", exact: true }).click();
  await owner.getByText("Role updated.", { exact: true }).waitFor();
}

browserTest("WRK-01", "Viewer permissions and promotion", async (t) => {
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
  await captureEvidence(viewer, "viewer-batch");
  assert.equal((await viewer.goto("/people/")).status(), 403);
  await owner.goto("/people/");
  const role = owner.getByRole("row").filter({ hasText: member.username });
  await role.getByLabel(`Role for ${member.username}`).selectOption("processor");
  await role.getByRole("button", { name: "Save role" }).click();
  await owner.getByText("Role updated.", { exact: true }).waitFor();
  await viewer.goto("/");
  await viewer.getByRole("button", { name: "Process files", exact: true }).waitFor();
});


browserTest("WRK-02", "Cross-company records are private", async (t) => {
  const owner = await openPage(t);
  await register(owner, "isolated-owner");
  await upload(owner, [sampleXml]);
  const ownerBatch = new URL(owner.url()).pathname;
  const outsider = await openPage(t);
  await register(outsider, "outsider");
  assert.equal((await outsider.goto(ownerBatch)).status(), 404);
  await captureEvidence(outsider, "foreign-batch-not-found");
});


browserTest("WRK-03", "Copy invitation and fill company", async (t) => {
  const ownerPage = await openPage(t);
  const owner = await register(ownerPage, "company-owner");
  const code = await generateInvitation(ownerPage);
  await assertCodeCopy(ownerPage, code);
  await captureEvidence(ownerPage, "copied-invitation");
  const applicant = await openPage(t);
  await applicant.goto("/sign-up/");
  const company = applicant.getByLabel("Company name:", { exact: true });
  const invitation = applicant.getByLabel("Invitation code:", { exact: true });
  await invitation.fill(code);
  await applicant.getByText(`Invitation for ${owner.company}. The company owner will review your request.`, { exact: true }).waitFor();
  assert.equal(await company.inputValue(), owner.company);
  assert.equal(await company.getAttribute("readonly"), "");
  await captureEvidence(applicant, "company-filled");
  await invitation.clear();
  assert.equal(await company.inputValue(), "");
  assert.equal(await company.getAttribute("readonly"), null);
});


browserTest("WRK-04", "Join request validates before submit", async (t) => {
  const ownerPage = await openPage(t);
  const owner = await register(ownerPage, "company-owner");
  const applicant = await openPage(t);
  await requestToJoin(applicant, owner.company, { verifyInlineValidation: true });
  await captureEvidence(applicant, "join-request-in-progress");
  assert.equal((await applicant.goto("/documents/")).status(), 403);
});


browserTest("WRK-05", "Read badges and pending join queues", async (t) => {
  const ownerPage = await openPage(t);
  const owner = await register(ownerPage, "company-owner");
  const applicant = await openPage(t);
  const founder = await openPage(t);
  const companyAdminLink = ownerPage.getByRole("navigation", { name: "Workspace", exact: true })
    .getByRole("link", { name: "Company administration", exact: true });
  const badge = companyAdminLink.locator("[data-notification-count]");
  await badge.waitFor({ state: "hidden" });
  await signIn(founder, SYSTEM_OWNER, SEEDED_PASSWORD);
  const notifications = founder.locator("[data-notifications-url]");
  const bell = notifications.locator("summary");
  const adminBadge = founder.getByRole("link", { name: "User administration", exact: true }).first()
    .locator("[data-notification-count]");
  await founder.goto("/system/users/");
  const applicantName = await requestToJoin(applicant, owner.company);
  await ownerPage.bringToFront();
  await ownerPage.evaluate(() => window.dispatchEvent(new Event("focus")));
  await badge.waitFor({ state: "visible" });
  assert.equal(await badge.textContent(), "1");
  await captureEvidence(ownerPage, "company-administration-pending-badge");

  await founder.bringToFront();
  await founder.evaluate(() => window.dispatchEvent(new Event("focus")));
  await adminBadge.waitFor({ state: "visible" });
  assert.ok(Number(await adminBadge.textContent()) >= 1);
  await founder.goto("/system/users/");
  await bell.click();
  await notifications.getByRole("button", { name: new RegExp(`New join request.*${applicantName}`) }).waitFor();
  await notifications.getByRole("button", { name: "Mark all as read", exact: true }).click();
  await notifications.getByText("No unread notifications.", { exact: true }).waitFor();
  await adminBadge.waitFor({ state: "hidden" });
  await captureEvidence(founder, "system-notifications-marked-read");
  await bell.press("Escape");
  await founder.getByRole("link", { name: /^Join requests · [1-9]/ }).click();
  const pending = founder.getByRole("row").filter({ hasText: applicantName });
  await pending.getByRole("cell", { name: owner.company, exact: true }).waitFor();
  await captureEvidence(founder, "system-join-request-company-column");
  await pending.getByRole("link", { name: "Review request", exact: true }).click();
  const joinDetail = founder.getByRole("region", { name: "Join request", exact: true });
  await joinDetail.getByText(/The company owner can review the request/).waitFor();
  assert.equal(await joinDetail.getByRole("button", { name: "Approve request", exact: true }).count(), 0);
  await captureEvidence(founder, "system-join-request-review-scope");
  await companyAdminLink.click();
  await ownerPage.getByRole("heading", { name: "Company administration", exact: true }).waitFor();
  await ownerPage.getByRole("link", { name: "Join requests · 1", exact: true }).waitFor();
  const companyNotifications = ownerPage.locator('[data-notifications-url][data-notification-scope="company"]');
  await companyNotifications.locator("summary").click();
  const joinNotification = companyNotifications.getByRole("button", { name: new RegExp(applicantName) });
  await joinNotification.waitFor();
  await captureEvidence(ownerPage, "company-join-notification");
  await joinNotification.click();
  await badge.waitFor({ state: "hidden" });
  await ownerPage.getByRole("link", { name: "All join requests", exact: true }).waitFor();
  await companyAdminLink.click();
  await ownerPage.getByRole("link", { name: "Join requests · 1", exact: true }).click();
  await ownerPage.getByRole("row").filter({ hasText: applicantName }).getByRole("button", { name: "Approve request", exact: true }).click();
  await ownerPage.getByText("Join request approved.", { exact: true }).waitFor();
  await ownerPage.goto("/people/");
  await ownerPage.getByRole("link", { name: "Join requests", exact: true }).waitFor();
  await captureEvidence(ownerPage, "pending-count-cleared");
  assert.equal((await applicant.goto("/documents/")).status(), 200);
});


browserTest("WRK-06", "Join approval respects member limit", async (t) => {
  const ownerPage = await openPage(t);
  const owner = await register(ownerPage, "company-owner");
  const admin = await openPage(t);
  const applicant = await openPage(t);
  const founder = await openPage(t);
  await registerCompanyAdmin(ownerPage, admin);
  const applicantName = await requestToJoin(applicant, owner.company);
  await ownerPage.goto("/people/requests/");
  const approval = ownerPage.getByRole("row").filter({ hasText: applicantName })
    .getByRole("button", { name: "Approve request", exact: true });
  assert.equal(await approval.isEnabled(), false);
  await captureEvidence(ownerPage, "company-member-limit-reached");
  await signIn(founder, SYSTEM_OWNER, SEEDED_PASSWORD);
  await founder.goto("/system/users/");
  await openManagedCompany(founder, owner.company);
  await founder.getByLabel("Maximum members:", { exact: true }).fill("3");
  await founder.getByRole("button", { name: "Save member limit", exact: true }).click();
  await founder.getByText("Member limit updated.", { exact: true }).waitFor();
  await ownerPage.reload();
  await admin.goto("/people/");
  await admin.getByRole("link", { name: /^Join requests/ }).click();
  const requestRow = admin.getByRole("row").filter({ hasText: applicantName });
  assert.equal(await requestRow.getByRole("button", { name: "Approve request", exact: true }).count(), 0);
  await captureEvidence(admin, "company-admin-join-requests");
  await approval.click();
  await ownerPage.getByText("Join request approved.", { exact: true }).waitFor();
  assert.equal((await applicant.goto("/documents/")).status(), 200);
  assert.equal((await admin.goto("/system/users/")).status(), 403);
});


browserTest("WRK-07", "Company admin locks and audits members", async (t) => {
  const ownerPage = await openPage(t);
  const owner = await register(ownerPage, "company-owner");
  const admin = await openPage(t);
  const applicant = await openPage(t);
  await registerCompanyAdmin(ownerPage, admin);
  const founder = await openPage(t);
  await signIn(founder, SYSTEM_OWNER, SEEDED_PASSWORD);
  await openManagedCompany(founder, owner.company);
  await founder.getByLabel("Maximum members:", { exact: true }).fill("3");
  await founder.getByRole("button", { name: "Save member limit", exact: true }).click();
  await founder.getByText("Member limit updated.", { exact: true }).waitFor();
  const applicantName = await requestToJoin(applicant, owner.company);
  await approveInvited(ownerPage, applicant, applicantName);
  await admin.goto("/people/");
  const memberRow = admin.getByRole("row").filter({ hasText: applicantName });
  await memberRow.getByText("Manage access", { exact: true }).click();
  await memberRow.getByLabel("Reason", { exact: true }).fill("Company access review");
  await memberRow.getByRole("button", { name: "Lock account", exact: true }).click();
  await memberRow.getByText("Locked", { exact: true }).waitFor();
  await captureEvidence(admin, "company-admin-member-lock");
  await memberRow.getByText("Manage access", { exact: true }).click();
  await memberRow.getByLabel("Reason", { exact: true }).fill("Company access restored");
  await memberRow.getByRole("button", { name: "Unlock account", exact: true }).click();
  await memberRow.getByText("Active", { exact: true }).waitFor();
  await admin.getByRole("link", { name: "Activity history", exact: true }).click();
  await admin.getByLabel("Action", { exact: true }).selectOption("lock");
  await admin.getByRole("button", { name: "Filter", exact: true }).click();
  await admin.getByRole("cell", { name: "Company access review", exact: true }).waitFor();
  await captureEvidence(admin, "company-admin-filtered-activity");
});


browserTest("WRK-08", "Company rename and limit audit", async (t) => {
  const ownerPage = await openPage(t);
  const owner = await register(ownerPage, "company-owner");
  const founder = await openPage(t);
  await ownerPage.goto("/people/");
  const originalName = owner.company;
  owner.company = `${originalName} Logistics`;
  await ownerPage.getByLabel("Company name:", { exact: true }).fill(owner.company);
  await ownerPage.getByRole("button", { name: "Save company name", exact: true }).click();
  await ownerPage.getByText("Company name updated.", { exact: true }).waitFor();
  await captureEvidence(ownerPage, "company-name-settings");
  await ownerPage.getByRole("link", { name: "Activity history", exact: true }).click();
  await ownerPage.getByText(`${originalName} → ${owner.company}`, { exact: true }).waitFor();
  await captureEvidence(ownerPage, "owner-activity-history");
  await signIn(founder, SYSTEM_OWNER, SEEDED_PASSWORD);
  await founder.goto("/system/users/");
  await openManagedCompany(founder, owner.company);
  await founder.getByLabel("Maximum members:", { exact: true }).fill("3");
  await founder.getByRole("button", { name: "Save member limit", exact: true }).click();
  await founder.getByText("Member limit updated.", { exact: true }).waitFor();
  await founder.getByRole("link", { name: "Activity history", exact: true }).click();
  await founder.getByText(`${originalName} → ${owner.company}`, { exact: true }).waitFor();
  await founder.getByText("2 → 3", { exact: true }).waitFor();
  await captureEvidence(founder, "system-activity-history");
});

const assert = require("node:assert/strict");
const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { generateInvitation, register } = require("../../support/accounts.cjs");

browserTest("WRK-09", "Keep the company fixed in two browser tabs", async (t) => {
  const accountTab = await openPage(t);
  const ownerTab = await openPage(t);
  const account = await register(accountTab, "workspace-account");
  const owner = await register(ownerTab, "workspace-second");
  await ownerTab.goto("/profile/");
  await ownerTab.getByLabel("Invoice approval mode").selectOption("two_step");
  await ownerTab.getByRole("button", { name: "Save approval mode" }).click();
  const code = await generateInvitation(ownerTab, "viewer");

  await accountTab.goto("/workspaces/");
  await accountTab.getByLabel("Invitation code:").fill(code);
  await accountTab.getByRole("button", { name: "Send join request" }).click();
  await accountTab.getByText("Join request sent. The company owner will review it.", { exact: true }).waitFor();
  await ownerTab.goto("/people/requests/");
  await ownerTab.getByRole("row").filter({ hasText: account.username })
    .getByRole("button", { name: "Approve request" }).click();
  await ownerTab.getByText("Join request approved.", { exact: true }).waitFor();

  await accountTab.reload();
  const first = await accountTab.getByRole("link", { name: account.company, exact: true }).getAttribute("href");
  const second = await accountTab.getByRole("link", { name: owner.company, exact: true }).getAttribute("href");
  assert.match(first, /^\/workspaces\/\d+\/$/);
  assert.notEqual(first, second);
  await captureEvidence(accountTab, "available-companies");

  const secondTab = await accountTab.context().newPage();
  const origin = new URL(accountTab.url()).origin;
  await accountTab.goto(origin + first);
  await secondTab.goto(origin + second);
  await accountTab.getByRole("button", { name: "Process files", exact: true }).waitFor();
  await secondTab.getByText(owner.company, { exact: true }).waitFor();
  assert.equal(await secondTab.getByRole("button", { name: "Process files", exact: true }).count(), 0);
  assert.equal(await secondTab.getByRole("link", { name: "Documents", exact: true }).getAttribute("href"),
    second + "documents/");
  assert.equal(await accountTab.getByRole("link", { name: "Documents", exact: true }).getAttribute("href"),
    first + "documents/");
  await accountTab.bringToFront();
  await captureEvidence(accountTab, "company-specific-links");
});

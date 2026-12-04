const assert = require("node:assert/strict");
const { browserTest, captureEvidence, openPage } = require("../../support/run.cjs");
const { SEEDED_PASSWORD, SYSTEM_OWNER, register, signIn } = require("../../support/accounts.cjs");

browserTest("SET-01", "Profile roles and security page", async (t) => {
  const page = await openPage(t);
  const mobile = await openPage(t, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const username = SYSTEM_OWNER;
  const password = SEEDED_PASSWORD;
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
  await captureEvidence(page, "settings-desktop");
  await captureEvidence(mobile, "settings-mobile");

  await mobile.getByRole("link", { name: "Change password", exact: true }).click();
  await mobile.getByRole("heading", { name: "Change password", exact: true }).waitFor();
  assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth), 390);
  await captureEvidence(mobile, "change-password-mobile");
  await mobile.getByRole("link", { name: "Cancel", exact: true }).click();
  await mobile.getByRole("heading", { name: "Settings", exact: true }).waitFor();
});


browserTest("SET-02", "Invalid profile email", async (t) => {
  const page = await openPage(t);
  await signIn(page, SYSTEM_OWNER, SEEDED_PASSWORD);
  await page.goto("/profile/");
  const profile = page.getByRole("region", { name: "Profile", exact: true });
  const email = profile.locator("#id_email");
  await email.fill("invalid-email");
  assert.equal(await email.evaluate((field) => field.validity.typeMismatch), true);
  await profile.locator("form").evaluate((form) => { form.noValidate = true; });
  await profile.getByRole("button", { name: "Save profile", exact: true }).click();
  await profile.getByText("Enter a valid email address.", { exact: true }).waitFor();
  assert.equal(await email.getAttribute("aria-invalid"), "true");
  await captureEvidence(page, "settings-invalid-email");
  await page.goto("/profile/");
  assert.equal(await email.inputValue(), "alex@example.com");
});


browserTest("SET-03", "Wrong current password", async (t) => {
  const page = await openPasswordSettings(t);
  await page.getByRole("heading", { name: "Change password", exact: true }).waitFor();
  assert.equal(new URL(page.url()).pathname, "/settings/password/");
  await captureEvidence(page, "change-password-desktop");
  const credentials = page.getByRole("region", { name: "Change password", exact: true });
  await credentials.locator("#id_old_password").fill("Incorrect-password-2026");
  await credentials.locator("#id_new_password1").fill("Synthetic-new-password-502");
  await credentials.locator("#id_new_password2").fill("Synthetic-new-password-502");
  await credentials.getByRole("button", { name: "Change password", exact: true }).click();
  await credentials.getByText(/Your old password was entered incorrectly/).waitFor();
  assert.equal(await credentials.locator("#id_old_password").getAttribute("aria-invalid"), "true");
  await captureEvidence(page, "settings-incorrect-password");
});


browserTest("SET-04", "Mismatched password confirmation", async (t) => {
  const page = await openPasswordSettings(t);
  const credentials = page.getByRole("region", { name: "Change password", exact: true });
  await credentials.locator("#id_old_password").fill(SEEDED_PASSWORD);
  await credentials.locator("#id_new_password1").fill("Synthetic-new-password-502");
  await credentials.locator("#id_new_password2").fill("Different-new-password-392");
  await credentials.getByRole("button", { name: "Change password", exact: true }).click();
  await credentials.getByText(/The two password fields didn.t match/).waitFor();
  assert.equal(await credentials.locator("#id_new_password2").getAttribute("aria-invalid"), "true");
  await captureEvidence(page, "settings-password-confirmation-error");

  await credentials.getByRole("link", { name: "Cancel", exact: true }).click();
  await page.getByRole("heading", { name: "Settings", exact: true }).waitFor();
});


browserTest("SET-05", "Password update", async (t) => {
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
  await captureEvidence(passwordUser, "profile-after-update");
});


async function openPasswordSettings(t) {
  const page = await openPage(t);
  await signIn(page, SYSTEM_OWNER, SEEDED_PASSWORD);
  await page.goto("/profile/");
  await page.getByRole("region", { name: "Security", exact: true }).getByRole("link", { name: "Change password", exact: true }).click();
  await page.getByRole("heading", { name: "Change password", exact: true }).waitFor();
  return page;
}

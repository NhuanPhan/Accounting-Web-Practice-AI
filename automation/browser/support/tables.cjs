const assert = require("node:assert/strict");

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

module.exports = { assertSortCycle };

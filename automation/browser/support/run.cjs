const { spawn } = require("node:child_process");
const { existsSync } = require("node:fs");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { after, before, test } = require("node:test");
const { chromium } = require("playwright");

const root = path.resolve(__dirname, "../../..");
const venvPython = path.join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const python = process.env.SMARTLEDGER_TEST_PYTHON || (existsSync(venvPython) ? venvPython : "python");
const evidenceDir = process.env.SMARTLEDGER_TEST_EVIDENCE_DIR;
const testRuns = new WeakMap();
const pageRuns = new WeakMap();

let testRoot;
let testData;
let testServer;
let serverClosed = false;
let browser;
let baseUrl;

function startServer() {
  testServer = spawn(python, ["-u", "-m", "automation.browser_server"], {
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
  const run = testRuns.get(t);
  run.pages.push(page);
  pageRuns.set(page, run);
  page.setDefaultTimeout(7000);
  page.setDefaultNavigationTimeout(10000);
  return page;
}

function fixtureFile(name) {
  return path.join(testData, name);
}

async function captureEvidence(page, checkpoint) {
  if (!evidenceDir) return;
  const output = path.resolve(root, evidenceDir);
  await fs.mkdir(output, { recursive: true });
  const filename = `${pageRuns.get(page).id}--${checkpoint}.png`;
  await page.screenshot({
    path: path.join(output, filename),
    fullPage: true,
    animations: "disabled",
    caret: "hide",
    timeout: 5000,
  });
  console.log("Evidence " + filename);
}

function browserTest(id, name, callback, { timeout = 45000 } = {}) {
  test(`${id} ${name}`, { timeout }, async (t) => {
    const pages = [];
    testRuns.set(t, { id, pages });
    try {
      await callback(t);
    } catch (error) {
      if (evidenceDir) {
        await Promise.all(pages.map(async (page, index) => {
          if (page.isClosed()) return;
          const checkpoint = `failed-${index + 1}`;
          try {
            await captureEvidence(page, checkpoint);
          } catch (captureError) {
            console.error(`Could not capture ${id}--${checkpoint}.png. ${captureError.message}`);
          }
        }));
      }
      throw error;
    }
  });
}

module.exports = { browserTest, captureEvidence, fixtureFile, openPage };

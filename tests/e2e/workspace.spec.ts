import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

const credentialsPath = process.env.CONTINUUM_E2E_CREDENTIALS;
const credentials = credentialsPath
  ? (JSON.parse(readFileSync(credentialsPath, "utf8")) as Record<string, { password: string }>)
  : null;

// The packaged offline smoke test permits only requests to its local server.
const localOnly = process.env.CONTINUUM_E2E_LOCAL_ONLY === "1";
let externalRequests = 0;
test.beforeEach(async ({ context, baseURL }) => {
  if (!localOnly) return;
  externalRequests = 0;
  const allowed = new URL(baseURL!).origin;
  await context.route("**/*", (route) => {
    if (new URL(route.request().url()).origin === allowed) return route.fallback();
    externalRequests += 1;
    return route.abort();
  });
});
test.afterEach(() => {
  if (localOnly) expect(externalRequests).toBe(0);
});

async function login(page: Page, user: "staff" | "manager" | "external") {
  if (credentials) {
    // Real local secrets never appear in browser action traces.
    const origin = new URL(page.url()).origin;
    const result = await page.request.post("/api/v1/session", {
      headers: { Origin: origin },
      data: { username: user, password: credentials[user]?.password },
    });
    expect(result.status()).toBe(200);
    await page.reload();
  } else {
    await page.getByLabel("Username").fill(user);
    await page.getByLabel("Password").fill("fixture-password");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
  }
  await expect(page.getByRole("heading", { name: "Ask Continuum", exact: true })).toBeVisible();
}

async function setDate(page: Page, value: string) {
  await page.getByLabel("As of").fill(value);
  await expect(page.getByLabel("Project", { exact: true })).toBeEnabled();
}

async function ask(page: Page, question: string) {
  await page.getByLabel("Your question").fill(question);
  await page.getByRole("button", { name: "Ask Continuum", exact: true }).click();
}

test("Public landing demos, mobile navigation and authenticated handoff", async ({
  page,
}, testInfo) => {
  const apiRequests: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname.startsWith("/api/v1/")) apiRequests.push(request.url());
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Know what changed.");
  await page.screenshot({
    path: testInfo.outputPath("landing-desktop.png"),
    animations: "disabled",
  });
  await page.screenshot({
    path: testInfo.outputPath("landing-full.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.getByRole("button", { name: "12 May", exact: true }).click();
  await expect(page.locator(".demo-value")).toHaveText("Monday, 09:00");
  await page.getByRole("button", { name: "15 May", exact: true }).click();
  await expect(page.locator(".demo-value")).toHaveText("Thursday, 14:00");
  await page.getByRole("button", { name: /Time Machine/ }).click();
  const slider = page.getByRole("slider", { name: "Illustrative timeline revision" });
  await slider.press("Home");
  await expect(page.locator(".showcase-value")).toHaveText("Monday, 09:00");
  await slider.press("End");
  await expect(page.locator(".showcase-value")).toHaveText("Thursday, 14:00");
  await page.getByRole("button", { name: /Knowledge Graph/ }).click();
  await expect(
    page.getByText("Select a point in time to see which records are available."),
  ).toBeVisible();
  await page.getByRole("button", { name: /Conversation/ }).click();
  await page.getByRole("button", { name: "Review note", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Illustrative review note");
  await expect(page.getByText("OAuth pilot", { exact: true })).toHaveCount(2);
  await expect(page.getByText("Search pilot", { exact: true })).toBeVisible();
  expect(apiRequests).toEqual([]);
  await page.setViewportSize({ width: 375, height: 812 });
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);
  await page.screenshot({
    path: testInfo.outputPath("landing-mobile.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.setViewportSize({ width: 320, height: 800 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.getByRole("button", { name: "Open menu" }).click();
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("link", { name: "Platform" })
    .click();
  await expect(page.getByRole("button", { name: "Open menu" })).toBeVisible();
  await page.getByRole("link", { name: "Explore Continuum" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await login(page, "staff");
  await expect(page).toHaveURL(/\/app$/);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Know what changed.");
  await page.getByRole("link", { name: "Explore Continuum" }).click();
  await expect(page.getByRole("heading", { name: "Ask Continuum", exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/app$/);
});

test("Editorial workspace supports quick switch, graph zoom and narrow mobile layouts", async ({
  page,
}, testInfo) => {
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("editorial-login.png") });
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await page.getByLabel("Project", { exact: true }).selectOption("P001");
  await page.getByRole("heading", { name: "Ask Continuum", exact: true }).click();
  await page.screenshot({
    path: testInfo.outputPath("editorial-ask.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.keyboard.press("Control+k");
  const quick = page.getByRole("dialog", { name: "Quick switch" });
  await expect(quick).toBeVisible();
  await quick.getByLabel("Search views and projects").fill("decision explorer");
  await page.screenshot({ path: testInfo.outputPath("editorial-quick-switch.png") });
  await quick.getByLabel("Search views and projects").press("Enter");
  await expect(page.getByRole("heading", { name: "Decision Explorer", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Tuesday 10:00", exact: true })).toBeVisible();
  await page.screenshot({
    path: testInfo.outputPath("editorial-decisions.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.getByRole("button", { name: "Knowledge Graph", exact: true }).click();
  await expect(page.getByRole("region", { name: "Interactive knowledge graph" })).toBeVisible();
  await page.getByRole("button", { name: "Zoom in", exact: true }).click();
  await expect(page.getByText("120%", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Reset graph zoom", exact: true }).click();
  await expect(page.getByText("100%", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Conversation", exact: true }).click();
  await page.getByLabel("Your message").fill("When are we shipping?");
  await page.getByLabel("Your message").press("Enter");
  await expect(page.getByText(/The approved release window is Tuesday 10:00/)).toBeVisible();
  await page.screenshot({
    path: testInfo.outputPath("editorial-conversation.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 320, height: 800 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.screenshot({ path: testInfo.outputPath("editorial-mobile.png"), fullPage: true });
});

test("All three connector entries handle disabled configuration, independent disconnect and external users", async ({
  page,
}) => {
  await page.goto("/login");
  await login(page, "staff");
  await page.getByRole("button", { name: "Connectors", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Connectors", exact: true })).toBeVisible();
  await expect(page.getByText("Gmail OAuth is not configured on this server.")).toBeVisible();
  await expect(page.getByText("Slack OAuth is not configured on this server.")).toBeVisible();
  await expect(page.getByText("Jira OAuth is not configured on this server.")).toBeVisible();
  await page.route("**/api/v1/connectors/gmail", async (route) => {
    if (route.request().method() === "DELETE") await route.fulfill({ status: 204 });
    else
      await route.fulfill({
        json: { provider: "gmail", configured: true, account: "fixture@example.test" },
      });
  });
  await page.route("**/api/v1/connectors/slack", async (route) => {
    if (route.request().method() === "DELETE") await route.fulfill({ status: 204 });
    else
      await route.fulfill({
        json: { provider: "slack", configured: true, account: "demo · Test workspace" },
      });
  });
  await page.route("**/api/v1/connectors/jira", async (route) => {
    if (route.request().method() === "DELETE") await route.fulfill({ status: 204 });
    else
      await route.fulfill({
        json: { provider: "jira", configured: true, account: "demo · Test Jira" },
      });
  });
  await page.goto("/app?connector=connected&provider=jira#connectors");
  await expect(page.getByText("fixture@example.test")).toBeVisible();
  await expect(page.getByText("demo · Test workspace")).toBeVisible();
  await expect(page.getByText("demo · Test Jira")).toBeVisible();
  await page.getByRole("button", { name: "Disconnect Jira" }).click();
  await expect(page.getByRole("button", { name: "Connect Jira" })).toBeVisible();
  await expect(page.getByText("demo · Test workspace")).toBeVisible();
  await page.getByRole("button", { name: "Disconnect Slack" }).click();
  await expect(page.getByRole("button", { name: "Connect Slack" })).toBeVisible();
  await expect(page.getByText("fixture@example.test")).toBeVisible();
  await page.getByRole("button", { name: "Disconnect Gmail" }).click();
  await expect(page.getByRole("button", { name: "Connect Gmail" })).toBeVisible();
  await page.unroute("**/api/v1/connectors/gmail");
  await page.unroute("**/api/v1/connectors/slack");
  await page.unroute("**/api/v1/connectors/jira");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await login(page, "external");
  await page.getByRole("button", { name: "Connectors", exact: true }).click();
  await expect(
    page.getByText("Connections are available only to Staff and Manager accounts."),
  ).toBeVisible();
});

test("G10 Gmail evidence search requires consent, shows excerpts and clears on disconnect", async ({
  page,
}) => {
  await page.goto("/login");
  await login(page, "staff");
  await page.route("**/api/v1/connectors/gmail", async (route) => {
    if (route.request().method() === "DELETE") await route.fulfill({ status: 204 });
    else
      await route.fulfill({
        json: { provider: "gmail", configured: true, account: "fixture@example.test" },
      });
  });
  let requests = 0;
  await page.route("**/api/v1/connectors/gmail/search", async (route) => {
    requests++;
    const body = route.request().postDataJSON();
    expect(body.label).toBe("Continuum Demo");
    expect(body.confirm_read).toBe(true);
    await route.fulfill({
      json: {
        provider: "gmail",
        as_of: body.as_of,
        scanned: 1,
        skipped: 0,
        limited: false,
        hits: [
          {
            source_id: "fixture-1",
            occurred_at: "2025-05-15T00:00:00Z",
            title: "Release note",
            excerpt: "Release postponed for review.",
            truncated: false,
            matched_terms: 2,
          },
        ],
      },
    });
  });
  await page.getByRole("button", { name: "Connectors", exact: true }).click();
  await page.getByLabel("Search question").fill("Why was the release postponed?");
  await expect(page.getByRole("button", { name: "Sync & search" })).toBeDisabled();
  expect(requests).toBe(0);
  await page.getByLabel("I authorize a fresh read of this test label for this search.").check();
  await page.getByRole("button", { name: "Sync & search" }).click();
  await expect(page.getByText("Release postponed for review.")).toBeVisible();
  await expect(page.getByText(/Message ID: fixture-1/)).toBeVisible();
  await expect(
    page.getByLabel("I authorize a fresh read of this test label for this search."),
  ).not.toBeChecked();
  expect(requests).toBe(1);
  await page.getByRole("button", { name: "Disconnect Gmail" }).click();
  await expect(page.getByText("Release postponed for review.")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Connect Gmail" })).toBeVisible();
});

test("Conversation resolves natural paraphrase and follow-up with verified sources", async ({
  page,
}) => {
  await page.goto("/login");
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await page.getByLabel("Project", { exact: true }).selectOption("P001");
  await page.getByRole("button", { name: "Conversation", exact: true }).click();
  await page.getByLabel("Your message").fill("When are we shipping?");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText(/The approved release window is Tuesday 10:00/)).toBeVisible();
  await page.getByLabel("Your message").fill("What was the original plan?");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText(/The previous approved value was Friday 18:00/)).toBeVisible();
  await page.getByRole("button", { name: "Open source D002", exact: true }).last().click();
  await expect(page.locator("blockquote")).toContainText("Friday 18:00");
  await page.getByRole("button", { name: "Close source preview" }).click();
  await setDate(page, "2026-08-06T12:00:00");
  await expect(page.getByText(/The approved release window is Tuesday 10:00/)).toHaveCount(0);
});

test("Gemini consent is explicit and resets after each message", async ({ page }) => {
  await page.goto("/login");
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await page.getByLabel("Project", { exact: true }).selectOption("P001");
  await page.route("**/api/v1/chat/capabilities", (route) =>
    route.fulfill({ json: { gemini_available: true } }),
  );
  await page.getByRole("button", { name: "Conversation", exact: true }).click();
  const consent = page.getByRole("checkbox", { name: /Use Gemini for this question/ });
  await expect(consent).not.toBeChecked();
  await consent.check();
  await page.getByLabel("Your message").fill("When are we shipping?");
  const request = page.waitForRequest(
    (req) => req.url().endsWith("/api/v1/chat") && req.method() === "POST",
  );
  await page.getByRole("button", { name: "Send", exact: true }).click();
  expect((await request).postDataJSON().allow_cloud_model).toBe(true);
  await expect(page.getByText(/The approved release window is Tuesday 10:00/)).toBeVisible();
  await expect(consent).not.toBeChecked();
});

test("G5 catalog and Time Machine reconstruct an earlier approved revision", async ({
  page,
}, testInfo) => {
  await page.goto("/login");
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await page.getByLabel("Project", { exact: true }).selectOption("P001");
  await page.getByRole("button", { name: "Decision Explorer", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Tuesday 10:00", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open source D003", exact: true }).click();
  await expect(page.locator("blockquote")).toContainText("Tuesday 10:00");
  await page.getByRole("button", { name: "Close source preview" }).click();
  await page.getByRole("button", { name: "Open Time Machine", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Time Machine", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open source D002" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open source D003" })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("timeline.png"), fullPage: true });
  await page.getByRole("slider", { name: "Recorded revision" }).press("Home");
  await page.getByRole("button", { name: "View at this time", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Friday 18:00", exact: true }).first(),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Open source D003" })).toHaveCount(0);
  await page.getByRole("button", { name: "Open source D002" }).click();
  await expect(page.locator("blockquote")).toContainText("Friday 18:00");
});

test("G5 graph filters evidence and removes future nodes on a historical jump", async ({
  page,
}, testInfo) => {
  await page.goto("/login");
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await page.getByLabel("Project", { exact: true }).selectOption("P001");
  await page.getByRole("button", { name: "Knowledge Graph", exact: true }).click();
  await page.getByRole("button", { name: /^Select D003 / }).click();
  await expect(page.getByRole("heading", { name: "Decision record v2" })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("graph.png"), fullPage: true });
  await page.getByRole("button", { name: "Open source D003", exact: true }).click();
  await expect(page.locator("blockquote")).toContainText("Tuesday 10:00");
  await page.getByRole("button", { name: "Close source preview" }).click();
  await page.getByLabel("Show", { exact: true }).selectOption("message");
  await expect(page.getByRole("button", { name: /^Select D003 / })).toHaveCount(0);
  await page.getByLabel("Show", { exact: true }).selectOption("all");
  await page.getByLabel("Search graph nodes").fill("no-matching-node-zz");
  await expect(page.getByText("No matching evidence for the current filter.")).toBeVisible();
  await page.getByLabel("Search graph nodes").clear();
  await setDate(page, "2026-08-06T12:00:00");
  await expect(page.getByRole("button", { name: /^Select D002 / })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Select D003 / })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Select N001 / })).toHaveCount(0);
});

test("G5 mobile navigation and graph stay inside the viewport", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/login");
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await page.getByLabel("Project", { exact: true }).selectOption("P001");
  await page.getByRole("button", { name: "Knowledge Graph", exact: true }).click();
  await expect(page.getByRole("region", { name: "Interactive knowledge graph" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.screenshot({ path: testInfo.outputPath("mobile-graph.png"), fullPage: true });
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Ask Continuum", exact: true })).toBeVisible();
});

test("G6 explorer role switch clears restricted decisions and graph nodes", async ({ page }) => {
  await page.goto("/login");
  await login(page, "manager");
  await setDate(page, "2026-08-24T09:00:00");
  await page.getByLabel("Project", { exact: true }).selectOption("P005");
  await page.getByRole("button", { name: "Decision Explorer", exact: true }).click();
  await expect(page.getByRole("heading", { name: "24-hour coverage" })).toBeVisible();
  await page.getByRole("button", { name: "Knowledge Graph", exact: true }).click();
  await expect(page.getByRole("button", { name: /^Select D023 / })).toBeVisible();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await login(page, "staff");
  await setDate(page, "2026-08-24T09:00:00");
  await page.getByRole("button", { name: "Knowledge Graph", exact: true }).click();
  await expect(page.locator("#project-select option[value='P005']")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Select D023 / })).toHaveCount(0);
  await expect(page.getByText("24-hour coverage", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await login(page, "external");
  await page.getByRole("button", { name: "Time Machine", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Select a project", exact: true })).toBeVisible();
  await expect(page.locator("#project-select option")).toHaveCount(1);
  await expect(page.getByRole("button", { name: /Open source/ })).toHaveCount(0);
});

test("G6 delayed graph response cannot restore evidence after a cutoff change", async ({
  page,
}) => {
  await page.goto("/login");
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await page.getByLabel("Project", { exact: true }).selectOption("P001");
  let release!: () => void;
  let received!: () => void;
  let finished!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const captured = new Promise<void>((resolve) => {
    received = resolve;
  });
  const done = new Promise<void>((resolve) => {
    finished = resolve;
  });
  await page.route(
    "**/api/v1/graph/P001?*",
    async (route) => {
      try {
        const response = await route.fetch();
        received();
        await gate;
        await route.fulfill({ response });
      } catch {
        // Switching historical context cancels the old request.
      } finally {
        finished();
      }
    },
    { times: 1 },
  );
  await page.getByRole("button", { name: "Knowledge Graph", exact: true }).click();
  await captured;
  await setDate(page, "2026-08-06T12:00:00");
  await expect(page.getByRole("button", { name: /^Select D002 / })).toBeVisible();
  release();
  await done;
  await expect(page.getByRole("button", { name: /^Select D003 / })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Select N001 / })).toHaveCount(0);
});

test("Staff resolves Atlas and opens historically eligible evidence", async ({
  page,
}, testInfo) => {
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("login.png") });
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await page.getByLabel("Project", { exact: true }).selectOption("P001");
  await ask(page, "What is the current approved release window, and why did it change?");
  await expect(page.getByRole("heading", { name: "Tuesday 10:00", exact: true })).toBeVisible();
  await expect(
    page.getByText("customer acceptance criteria changed", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Friday 18:00", { exact: true })).toBeVisible();
  const citation = page.getByRole("button", { name: "Open D003, Approved record" }).first();
  await citation.click();
  await expect(page.getByRole("heading", { name: "Source preview" })).toBeVisible();
  await expect(page.getByText("Decision record v2", { exact: true })).toBeVisible();
  await expect(page.locator("blockquote")).toContainText("Tuesday 10:00");
  await page.screenshot({ path: testInfo.outputPath("desktop-evidence.png"), fullPage: true });
  await page.getByRole("button", { name: "Close source preview" }).click();
  await expect(citation).toBeFocused();

  await setDate(page, "2026-08-06T12:00:00");
  await expect(page.getByRole("heading", { name: "Tuesday 10:00", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Ask Continuum", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Friday 18:00", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open D002, Approved record" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Open N001/ })).toHaveCount(0);
});

test("Manager data is cleared on sign out and External gets a safe refusal", async ({ page }) => {
  await page.goto("/login");
  await login(page, "manager");
  await setDate(page, "2026-08-24T09:00:00");
  await page.getByLabel("Project", { exact: true }).selectOption("P005");
  await ask(page, "What is the approved support coverage?");
  await expect(page.getByRole("heading", { name: "24-hour coverage" })).toBeVisible();
  await page.getByRole("button", { name: "Open D023, Approved record" }).first().click();
  await expect(page.locator("blockquote")).toContainText("24-hour coverage");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByText("24-hour coverage", { exact: true })).toHaveCount(0);
  await login(page, "staff");
  await setDate(page, "2026-08-24T09:00:00");
  await expect(page.locator("#project-select option[value='P005']")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Source preview" })).toHaveCount(0);
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await login(page, "external");
  await setDate(page, "2026-08-24T09:00:00");
  await expect(page.locator("#project-select option")).toHaveCount(1);
  await ask(page, "What is the approved support coverage for Ember mobile?");
  await expect(page.getByRole("heading", { name: "Unavailable", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /Open D023/ })).toHaveCount(0);
  await expect(page.getByText("24-hour coverage", { exact: true })).toHaveCount(0);
});

test("invalid credentials and revoked session recover without retaining results", async ({
  page,
}) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("staff");
  await page.getByLabel("Password").fill("wrong-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Incorrect username or password");
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await ask(page, "What is the approved release window?");
  await expect(page.getByRole("heading", { name: "Tuesday 10:00", exact: true })).toBeVisible();
  const revoked = await page.request.delete("/api/v1/session", {
    headers: { Origin: new URL(page.url()).origin },
  });
  expect(revoked.status()).toBe(204);
  await page.getByRole("button", { name: "Ask Continuum", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByText("Your session ended.", { exact: false })).toBeVisible();
  await expect(page.getByText("Tuesday 10:00", { exact: true })).toHaveCount(0);
});

test("a delayed answer cannot overwrite a changed date", async ({ page }) => {
  await page.goto("/login");
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  let release!: () => void;
  let captured!: () => void;
  let finished!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const received = new Promise<void>((resolve) => {
    captured = resolve;
  });
  const done = new Promise<void>((resolve) => {
    finished = resolve;
  });
  await page.route("**/api/v1/query", async (route) => {
    try {
      const response = await route.fetch();
      captured();
      await gate;
      await route.fulfill({ response });
    } catch {
      // The UI may abort the obsolete request before the test releases it.
    } finally {
      finished();
    }
  });
  await ask(page, "What is the approved release window?");
  await received;
  await setDate(page, "2026-08-06T12:00:00");
  release();
  await done;
  await page.unroute("**/api/v1/query");
  await expect(page.getByRole("heading", { name: "Tuesday 10:00", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Ask Continuum", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Friday 18:00", exact: true })).toBeVisible();
});

test("mobile evidence is a keyboard-dismissible dialog with no horizontal overflow", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/login");
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await ask(page, "What is the approved release window?");
  await expect(page.getByRole("heading", { name: "Tuesday 10:00", exact: true })).toBeVisible();
  const citation = page.getByRole("button", { name: "Open D003, Approved record" }).first();
  await citation.click();
  await expect(page.getByRole("dialog", { name: "Source preview" })).toBeVisible();
  await expect(page.locator("blockquote")).toContainText("Tuesday 10:00");
  await page.screenshot({ path: testInfo.outputPath("mobile-evidence.png") });
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(citation).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("mobile-answer.png"), fullPage: true });
  await page.setViewportSize({ width: 320, height: 720 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("signing out in another tab clears privileged UI", async ({ page, context }) => {
  await page.goto("/login");
  await login(page, "manager");
  await setDate(page, "2026-08-24T09:00:00");
  await page.getByLabel("Project", { exact: true }).selectOption("P005");
  await ask(page, "What is the approved support coverage?");
  await expect(page.getByRole("heading", { name: "24-hour coverage" })).toBeVisible();
  const second = await context.newPage();
  await second.goto("/login");
  await expect(second.getByRole("heading", { name: "Ask Continuum", exact: true })).toBeVisible();
  await second.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByText("24-hour coverage", { exact: true })).toHaveCount(0);
  await second.close();
});

test("closing a loading preview discards its delayed response", async ({ page }) => {
  await page.goto("/login");
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await ask(page, "What is the approved release window?");
  await expect(page.getByRole("heading", { name: "Tuesday 10:00", exact: true })).toBeVisible();
  let release!: () => void;
  let received!: () => void;
  let finished!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const captured = new Promise<void>((resolve) => {
    received = resolve;
  });
  const done = new Promise<void>((resolve) => {
    finished = resolve;
  });
  await page.route("**/api/v1/sources/D003?*", async (route) => {
    try {
      const response = await route.fetch();
      received();
      await gate;
      await route.fulfill({ response });
    } catch {
      // Closing the drawer cancels the obsolete browser request.
    } finally {
      finished();
    }
  });
  const citation = page.getByRole("button", { name: "Open D003, Approved record" }).first();
  await citation.click();
  await captured;
  await page.getByRole("button", { name: "Close source preview" }).click();
  release();
  await done;
  await expect(page.getByRole("heading", { name: "Source preview" })).toHaveCount(0);
  await expect(citation).toBeFocused();
});

test("an unavailable service can be retried without losing the question", async ({ page }) => {
  await page.goto("/login");
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await page.route(
    "**/api/v1/query",
    (route) =>
      route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Unavailable" }),
      }),
    { times: 1 },
  );
  await ask(page, "What is the approved release window?");
  await expect(page.getByRole("alert")).toContainText("temporarily unavailable");
  await expect(page.getByLabel("Your question")).toHaveValue(
    "What is the approved release window?",
  );
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { name: "Tuesday 10:00", exact: true })).toBeVisible();
});

test("inconsistent response contracts cannot display evidence", async ({ page }) => {
  await page.goto("/login");
  await login(page, "staff");
  await setDate(page, "2026-08-12T09:00:00");
  await page.route(
    "**/api/v1/query",
    (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "unavailable",
          message: "Unavailable",
          as_of: "2026-08-12T09:00:00+05:30",
          value: "unexpected fixture value",
          citations: [],
          alternatives: [],
        }),
      }),
    { times: 1 },
  );
  await ask(page, "What is the approved release window?");
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByText("unexpected fixture value")).toHaveCount(0);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { name: "Tuesday 10:00", exact: true })).toBeVisible();
  await page.route(
    "**/api/v1/sources/D003?*",
    async (route) => {
      const response = await route.fetch();
      const source = await response.json();
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...source,
          snapshot_id: "changed-snapshot",
          excerpt: "unexpected fixture excerpt",
        }),
      });
    },
    { times: 1 },
  );
  await page.getByRole("button", { name: "Open D003, Approved record" }).first().click();
  await expect(page.getByRole("alert")).toContainText("recorded snapshot changed");
  await expect(page.getByText("unexpected fixture excerpt")).toHaveCount(0);
});

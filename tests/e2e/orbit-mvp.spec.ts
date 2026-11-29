import { expect, test, type Locator } from "@playwright/test";

const capture = process.env.ORBIT_CAPTURE_MVP === "1";

test("synthetic showcase demonstrates the three operational domains", async ({ page }) => {
  test.skip(!capture, "Run with ORBIT_CAPTURE_MVP=1 to seed the showcase and capture the gallery.");
  test.setTimeout(90_000);
  const output = "output/orbit-mvp/screenshots";
  async function open(name: string) {
    await page.getByRole("button", { name, exact: true }).click();
    await expect(page.getByRole("heading", { name, exact: true, level: 1 })).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
  }
  async function screenshot(filename: string, focus?: Locator) {
    if (focus) {
      await expect(focus).toBeVisible();
      await focus.scrollIntoViewIfNeeded();
    }
    await page.screenshot({ path: `${output}/${filename}.png`, animations: "disabled" });
  }
  async function close() {
    await page.getByRole("button", { name: "Close detail" }).click();
  }

  await page.goto("/operations");
  await page.getByLabel("Username", { exact: true }).fill("showcase");
  await page.getByLabel("Password", { exact: true }).fill("fixture-password-123");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const workspace = page.getByLabel("Workspace", { exact: true });
  await workspace.selectOption({ label: "Synthetic · Meridian Client Services Showcase" });
  const process = page.getByLabel("Process filter");
  await process.selectOption({ label: "Client delivery" });
  await expect(page.getByText("SYNTHETIC DEMONSTRATION", { exact: true })).toBeVisible();
  await expect(page.getByText("23", { exact: true }).first()).toBeVisible();
  await screenshot("01-executive-dashboard");

  await open("Organization");
  await screenshot(
    "02-organization-explorer",
    page.getByRole("img", { name: "Configured organization relationships" }),
  );
  await open("Ownership");
  await expect(page.getByRole("cell", { name: "accountable", exact: true })).toBeVisible();
  await screenshot("03-ownership-and-authority");

  await open("SOP library");
  await page.getByRole("button", { name: "Inspect Client delivery operating procedure" }).click();
  await expect(page.getByRole("heading", { name: "Standard workflow" })).toBeVisible();
  await expect(page.getByText("Expedited route", { exact: true })).toBeVisible();
  await screenshot("04-sop-workflow");
  await close();

  await open("Processes");
  const routes = page.getByRole("heading", { name: "Intended and observed workflow" });
  await screenshot("05-intended-versus-actual", routes);
  const approval = page
    .getByRole("row")
    .filter({ has: page.getByRole("rowheader", { name: "Client approval", exact: true }) });
  await expect(approval.getByRole("cell", { name: "435", exact: true })).toBeVisible();
  const bottleneck = page.getByRole("heading", { name: "Stage waiting and bottlenecks" });
  await bottleneck.evaluate((heading) => heading.parentElement?.scrollIntoView({ block: "start" }));
  await screenshot("06-bottleneck-analysis", bottleneck);

  await open("Case explorer");
  await page.getByRole("button", { name: "Inspect DEL-101", exact: true }).click();
  await screenshot(
    "07-case-timeline",
    page.getByRole("heading", { name: "Observed event timeline" }),
  );
  await close();

  await open("Investigations");
  const investigation = page.locator("section").filter({
    has: page.getByRole("heading", { name: "Investigation history" }),
  });
  await investigation.getByRole("button", { name: /^Inspect / }).click();
  await expect(page.getByRole("dialog").getByText("Avery Morgan", { exact: true })).toBeVisible();
  await page.locator(".orbit-supporting-evidence summary").first().click();
  await expect(page.getByText(/Synthetic entry for DEL-403/).first()).toBeVisible();
  await screenshot("08-investigation-and-evidence");
  await close();

  await open("Targets");
  await page.getByRole("button", { name: "Inspect Weekly completion target" }).click();
  await page.getByRole("button", { name: "Evaluate against evidence" }).click();
  await expect(
    page.locator("dl > div").filter({ hasText: "Estimated achievable range" }).locator("dd"),
  ).toHaveText("6 to 6");
  await screenshot("09-target-intelligence");

  await open("Optimization");
  await page.getByRole("button", { name: "Inspect Reduce approval queue waiting" }).click();
  await page.getByRole("button", { name: "Evaluate against evidence" }).click();
  await expect(page.getByText("108.75", { exact: true })).toBeVisible();
  await expect(page.getByText("potential conflict", { exact: true })).toBeVisible();
  await screenshot("10-optimization-scenario");

  await open("Operational analyst");
  await page.getByLabel("Your question").fill("Which mandatory controls are missing?");
  await page.getByRole("button", { name: "Ask analyst" }).click();
  await expect(page.getByText(/current matching findings/)).toBeVisible();
  await screenshot("11-operational-analyst");
  await page.getByRole("button", { name: "Open supporting event 1", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await close();
  await page.getByLabel("Your question").fill("Where are the biggest bottlenecks?");
  await page.getByRole("button", { name: "Ask analyst" }).click();
  await expect(page.getByText(/approval, with 435 minutes across eligible cases/)).toBeVisible();

  await open("Data & evidence");
  await process.selectOption("");
  const integrations = page.getByRole("heading", { name: "Interactive provider authorization" });
  await expect(page.getByText("Not configured", { exact: true })).toHaveCount(3);
  await integrations.evaluate((heading) =>
    heading.parentElement?.scrollIntoView({ block: "center" }),
  );
  await screenshot("12-integrations", integrations);

  await page.setViewportSize({ width: 390, height: 844 });
  await open("Overview");
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
    .toBeLessThanOrEqual(390);
  await screenshot("13-mobile-dashboard");
  await page.setViewportSize({ width: 1440, height: 980 });

  await workspace.selectOption({ label: "Synthetic · Northstar Technology Operations Showcase" });
  await process.selectOption({ label: "Incident response" });
  await open("Investigations");
  await expect(page.getByRole("button", { name: /Missing responsible executor/ })).toBeVisible();
  await workspace.selectOption({ label: "Synthetic · Cedar Procurement Showcase" });
  await process.selectOption({ label: "Procure to pay" });
  await open("Ownership");
  await expect(page.getByRole("cell", { name: "decision_authority", exact: true })).toHaveCount(2);
});

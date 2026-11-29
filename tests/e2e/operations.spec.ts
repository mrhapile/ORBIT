import { expect, test } from "@playwright/test";

test("organization to approved SOP, imported evidence, finding and conditional scenario", async ({
  page,
}) => {
  test.setTimeout(90_000);
  await page.goto("/operations");
  await page.getByLabel("Username", { exact: true }).fill("owner");
  await page.getByLabel("Password", { exact: true }).fill("fixture-password-123");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByLabel("Organization name").fill("Browser synthetic organization");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Organization", exact: true }).click();
  await page.getByLabel("Full name").fill("Synthetic steward");
  await page.getByLabel("Linked application member (optional)").selectOption({ label: "owner" });
  await page.getByRole("form").count();
  await page
    .locator("form")
    .filter({ has: page.getByRole("heading", { name: "Add organizational person" }) })
    .getByRole("button", { name: "Create", exact: true })
    .click();
  await expect(page.getByRole("cell", { name: "Synthetic steward", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Processes", exact: true }).click();
  await page.getByLabel("Process name").fill("Browser process");
  await page.getByLabel("Objective", { exact: true }).fill("Synthetic acceptance flow");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(
    page.locator(".orbit-process-row strong").filter({ hasText: "Browser process" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Ownership", exact: true }).click();
  for (const relationship of ["accountable", "approver"]) {
    await page.getByLabel("Process", { exact: true }).selectOption({ label: "Browser process" });
    await page.getByLabel("Person", { exact: true }).selectOption({ label: "Synthetic steward" });
    await page.getByLabel("Responsibility", { exact: true }).selectOption(relationship);
    await page.getByRole("button", { name: "Create", exact: true }).click();
    await expect(page.getByRole("cell", { name: relationship, exact: true })).toBeVisible();
  }
  await page.getByRole("button", { name: "SOP library", exact: true }).click();
  await page
    .locator("form")
    .filter({ has: page.getByRole("heading", { name: "Create structured SOP draft" }) })
    .getByLabel("Process", { exact: true })
    .selectOption({ label: "Browser process" });
  await page.getByLabel("SOP name").fill("Browser procedure");
  await page.getByLabel("Activities:", { exact: false }).fill("A | Intake\nB | Quality | control");
  await page.getByLabel("Standard route", { exact: false }).fill("A,B");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await page.getByRole("button", { name: "Inspect Browser procedure", exact: true }).click();
  await page.getByLabel("Action", { exact: true }).selectOption("submit-review");
  await page.getByRole("button", { name: "Apply governance action" }).click();
  await expect(page.getByText("in_review", { exact: true })).toBeVisible();
  await page.getByLabel("Action", { exact: true }).selectOption("approve");
  await page
    .getByLabel("Review rationale", { exact: true })
    .fill("Reviewed for synthetic browser test");
  await page.getByRole("button", { name: "Apply governance action" }).click();
  await expect(page.getByText("approved", { exact: true }).first()).toBeVisible();
  await page.getByRole("button", { name: "Close detail" }).click();
  await page.getByRole("button", { name: "Data & evidence", exact: true }).click();
  await page.getByLabel("Source name").fill("Browser evidence");
  await page.getByLabel("Logging declaration").selectOption("true");
  await page.getByLabel("Visibility and retention consent").selectOption("shared");
  await page
    .locator("form")
    .filter({ has: page.getByRole("heading", { name: "Register a manual operational source" }) })
    .getByRole("button", { name: "Create" })
    .click();
  await expect(page.getByRole("cell", { name: "Browser evidence", exact: true })).toBeVisible();
  const importForm = page
    .locator("form")
    .filter({ has: page.getByRole("heading", { name: "Preview JSON operational dataset" }) });
  await importForm
    .getByLabel("Process", { exact: true })
    .selectOption({ label: "Browser process" });
  await importForm.getByLabel("Authorized source").selectOption({ label: "Browser evidence" });
  const instant = new Date().toISOString();
  await page.getByLabel("Dataset JSON:", { exact: false }).fill(
    JSON.stringify({
      cases: [
        {
          source_id: "staged",
          external_id: "BROWSER-1",
          process_id: "staged",
          opened_at: instant,
          status: "complete",
        },
      ],
      events: ["start", "complete"].map((lifecycle) => ({
        source_id: "staged",
        external_id: lifecycle,
        case_ids: ["BROWSER-1"],
        activity: "A",
        step_instance: "A1",
        lifecycle,
        occurred_at: instant,
        source_record: "Synthetic recorded transaction",
      })),
    }),
  );
  await page.getByRole("button", { name: "Validate & preview" }).click();
  await page.getByRole("button", { name: "Confirm and import" }).click();
  await expect(page.getByText("Processing succeeded.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Processes", exact: true }).click();
  await page.getByRole("button", { name: "Analyze records" }).click();
  await expect(page.getByText("Processing succeeded.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Case explorer", exact: true }).click();
  const observedCases = page.locator("section.orbit-card").filter({
    has: page.getByRole("heading", { name: "Observed cases", exact: true }),
  });
  await expect(observedCases.getByRole("cell", { name: "BROWSER-1", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Inspect BROWSER-1", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Observed event timeline" })).toBeVisible();
  await page.getByRole("button", { name: /A · start/ }).click();
  await expect(page.getByText("Synthetic recorded transaction", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Close detail" }).click();
  await page.getByRole("button", { name: "Investigations", exact: true }).click();
  await page
    .getByRole("button", { name: /Required activity has no verified completion: Quality/ })
    .click();
  await page
    .getByLabel("Review rationale", { exact: true })
    .fill("Investigate missing quality control");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await page.getByRole("button", { name: "Close detail" }).click();
  await expect(page.getByRole("cell", { name: "open", exact: true })).toBeVisible();
  await page.getByLabel("Process filter").selectOption({ label: "Browser process" });
  await expect(page.getByRole("cell", { name: "open", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Ownership", exact: true }).click();
  await expect(page.getByRole("cell", { name: "accountable", exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "approver", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Optimization", exact: true }).click();
  await page.getByLabel("Process", { exact: true }).selectOption({ label: "Browser process" });
  await page.getByLabel("Scenario name").fill("Browser waiting scenario");
  await page.getByLabel("Eligible activity ID").fill("A");
  await page
    .getByLabel("Intervention and assumptions")
    .fill("Assume scheduling reduces waiting while preserving controls");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await page.getByRole("button", { name: "Inspect Browser waiting scenario", exact: true }).click();
  await page.getByRole("button", { name: "Evaluate against evidence" }).click();
  await expect(page.getByRole("heading", { name: "Evidence-grounded result" })).toBeVisible();
  await page.getByRole("button", { name: "Operational analyst", exact: true }).click();
  await page.getByLabel("Your question").fill("Which mandatory controls are missing?");
  await page.getByRole("button", { name: "Ask analyst" }).click();
  await expect(page.getByText("1 current matching findings.")).toBeVisible();
  await page.getByRole("button", { name: "Open supporting event 1" }).click();
  await expect(page.getByText("Synthetic recorded transaction", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Close detail" }).click();
  await page.getByLabel("Question", { exact: true }).selectOption("overview");
  await page.getByRole("button", { name: "Get grounded answer" }).click();
  await expect(page.getByText(/Authorized operational overview/)).toBeVisible();
  await page.getByRole("button", { name: "Overview", exact: true }).click();
  await page.screenshot({ path: "output/playwright/orbit-workflow.png", fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
    .toBe(true);
  await page.screenshot({ path: "output/playwright/orbit-mobile.png", fullPage: true });
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Sign in to ORBIT" })).toBeVisible();
});

test("workspace switching discards delayed records from the previous organization", async ({
  page,
}) => {
  await page.goto("/operations");
  await page.getByLabel("Username", { exact: true }).fill("owner");
  await page.getByLabel("Password", { exact: true }).fill("fixture-password-123");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const selector = page.getByLabel("Workspace", { exact: true });
  await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeVisible();
  const first = await selector
    .locator("option")
    .filter({ hasText: "Browser synthetic organization" })
    .getAttribute("value");
  expect(first).toBeTruthy();
  await selector.selectOption("");
  await page.getByLabel("Organization name").fill("Isolated second workspace");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByText("Your first process starts here", { exact: true })).toBeVisible();
  const second = await selector.inputValue();
  let release = () => {};
  let signalRequest = () => {};
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const intercepted = new Promise<void>((resolve) => {
    signalRequest = resolve;
  });
  await page.route(`**/organizations/${first}/workspace*`, async (route) => {
    const response = await route.fetch();
    signalRequest();
    await gate;
    await route.fulfill({ response }).catch(() => {});
  });
  await selector.selectOption(first!);
  await intercepted;
  await selector.selectOption(second);
  release();
  await expect(page.getByText("Your first process starts here", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Case explorer", exact: true }).click();
  await expect(page.getByRole("cell", { name: "BROWSER-1", exact: true })).toHaveCount(0);
  await expect(page.getByText("No records yet in this workspace.").first()).toBeVisible();
});

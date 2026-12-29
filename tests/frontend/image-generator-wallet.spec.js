const { test, expect } = require("@playwright/test");
const path = require("node:path");

async function openImageStudio(page, expectedBalance = 10) {
  await page.route("https://wallet.test/**", route => route.fulfill({
    contentType: "text/html",
    body: "<!doctype html><html><body></body></html>"
  }));
  await page.goto("https://wallet.test/");
  await page.evaluate(() => {
    localStorage.setItem("pwa-studio-api-url", "https://api.test.invalid");
    window.PWA_SUPABASE_CONFIG = { url: "https://supabase.test.invalid", publishableKey: "test-public-key" };
    window.supabase = {
      createClient: () => ({
        auth: {
          getSession: async () => ({ data: { session: { access_token: "test-session-token" } } }),
          onAuthStateChange: () => ({ data: { subscription: { unsubscribe() {} } } })
        }
      })
    };
    document.body.innerHTML = `
      <form id="imageGenerationForm">
        <textarea id="imageGenerationPrompt">A cinematic mountain landscape at sunrise</textarea>
        <select id="imageGenerationCharacter"></select>
        <p id="imageGenerationCharacterHint"></p>
        <select id="imageGenerationRatio"><option value="1:1" selected>Square</option></select>
        <select id="imageGenerationSize"><option value="1K" selected>1K</option></select>
        <button id="imageGenerationSubmit" type="submit">Generate</button>
      </form>
      <div id="imageGenerationFeedback"></div>
      <div id="imageCreditWallet"></div>
      <img id="imageGenerationPreview" hidden />
    `;
  });
  await page.addScriptTag({ path: path.resolve("image-generator-ui.js") });
  await expect(page.locator("#imageCreditWallet")).toContainText(expectedBalance + " кредитов доступно");
}

test("insufficient balance blocks generation without calling the generation endpoint", async ({ page }) => {
  let generationCalls = 0;
  await page.route("https://api.test.invalid/**", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname === "/api/credits/balance") {
      return route.fulfill({ json: { available_credits: 6, reserved_credits: 0 } });
    }
    if (url.pathname === "/api/characters") return route.fulfill({ json: [] });
    if (url.pathname === "/api/generation/image/estimate") {
      return route.fulfill({ json: {
        estimated_cost_usd: 0.067, estimated_credits: 7, available_credits: 6,
        credits_sufficient: false, can_generate: false, quote_id: "00000000-0000-4000-8000-000000000001"
      }});
    }
    if (url.pathname === "/api/generation/image") generationCalls += 1;
    return route.fulfill({ status: 404, json: { detail: "unexpected_test_request" } });
  });
  await openImageStudio(page, 6);
  await page.locator("#imageGenerationForm").evaluate(form => form.requestSubmit());
  await expect(page.locator("#imageGenerationFeedback")).toContainText("не хватает 1");
  expect(generationCalls).toBe(0);
});


test("configured owner can generate when internal credits are insufficient", async ({ page }) => {
  let generationCalls = 0;
  await page.route("https://api.test.invalid/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/credits/balance") {
      return route.fulfill({ json: { available_credits: 0, reserved_credits: 0 } });
    }
    if (url.pathname === "/api/characters") return route.fulfill({ json: [] });
    if (url.pathname === "/api/generation/image/estimate") {
      return route.fulfill({ json: {
        estimated_cost_usd: 0.067, estimated_credits: 7, available_credits: 0,
        owner_credit_exempt: true, credits_sufficient: true, can_generate: true,
        quote_id: "00000000-0000-4000-8000-000000000003"
      }});
    }
    if (url.pathname === "/api/generation/image") {
      generationCalls += 1;
      return route.fulfill({ json: {
        asset_id: "asset-owner-1", job_id: "job-owner-1", credits_charged: 0,
        owner_credit_exempt: true
      }});
    }
    if (url.pathname === "/api/media/asset-owner-1/preview") {
      return route.fulfill({ status: 500, json: { detail: "preview_unavailable" } });
    }
    return route.fulfill({ status: 404, json: { detail: "unexpected_test_request" } });
  });
  await openImageStudio(page, 0);
  page.on("dialog", dialog => dialog.accept());
  await page.locator("#imageGenerationForm").evaluate(form => form.requestSubmit());
  await expect(page.locator("#imageGenerationFeedback")).toContainText("Генерация завершена!");
  await expect(page.locator("#imageGenerationFeedback")).toContainText("Внутренние кредиты не списывались");
  await expect(page.locator("#imageCreditWallet")).toContainText("внутренние кредиты не применяются");
  expect(generationCalls).toBe(1);
});

test("confirmed generation refreshes wallet and remains successful when preview fails", async ({ page }) => {
  let balanceReads = 0;
  let generationCalls = 0;
  await page.route("https://api.test.invalid/**", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname === "/api/credits/balance") {
      balanceReads += 1;
      return route.fulfill({ json: {
        available_credits: balanceReads === 1 ? 10 : 3,
        reserved_credits: 0
      }});
    }
    if (url.pathname === "/api/characters") return route.fulfill({ json: [] });
    if (url.pathname === "/api/generation/image/estimate") {
      return route.fulfill({ json: {
        estimated_cost_usd: 0.067, estimated_credits: 7, available_credits: 10,
        credits_sufficient: true, can_generate: true, quote_id: "00000000-0000-4000-8000-000000000002"
      }});
    }
    if (url.pathname === "/api/generation/image") {
      generationCalls += 1;
      return route.fulfill({ json: {
        asset_id: "asset-test-1", job_id: "job-test-1", credits_charged: 7
      }});
    }
    if (url.pathname === "/api/media/asset-test-1/preview") {
      return route.fulfill({ status: 500, json: { detail: "preview_unavailable" } });
    }
    return route.fulfill({ status: 404, json: { detail: "unexpected_test_request" } });
  });
  await openImageStudio(page);
  page.on("dialog", dialog => dialog.accept());
  await page.locator("#imageGenerationForm").evaluate(form => form.requestSubmit());
  await expect(page.locator("#imageGenerationFeedback")).toContainText("Генерация завершена!");
  await expect(page.locator("#imageGenerationFeedback")).toContainText("Списано 7 кредитов");
  await expect(page.locator("#imageGenerationFeedback")).toContainText("Медиатека");
  await expect(page.locator("#imageCreditWallet")).toContainText("3 кредитов доступно");
  expect(balanceReads).toBe(2);
  expect(generationCalls).toBe(1);
});

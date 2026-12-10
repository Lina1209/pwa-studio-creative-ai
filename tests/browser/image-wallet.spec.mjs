import { chromium } from "playwright";
import assert from "node:assert/strict";

const BASE = "http://127.0.0.1:4173";
const API = "https://pwa-studio-creative-ai.onrender.com";
const PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/WQAAAABJRU5ErkJggg==",
  "base64"
);

async function openStudio({ authenticated = true, balance = 6 } = {}) {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage();
  let generationCalls = 0;
  let currentBalance = balance;

  await page.addInitScript(({ authenticated }) => {
    window.localStorage.setItem("pwa-studio-api-url", "https://pwa-studio-creative-ai.onrender.com");
    window.supabase = {
      createClient: () => ({
        auth: {
          getSession: async () => ({
            data: {
              session: authenticated
                ? { access_token: "isolated-browser-test-token", user: { id: "00000000-0000-4000-8000-000000000001" } }
                : null
            }
          }),
          onAuthStateChange: () => ({ data: { subscription: { unsubscribe() {} } } })
        },
        from: () => ({
          select: () => ({ eq: () => ({ order: async () => ({ data: [], error: null }) }) })
        })
      })
    };
  }, { authenticated });

  await page.route("https://cdn.jsdelivr.net/**", route => route.abort());
  await page.route("https://cdn.tailwindcss.com/**", route => route.abort());
  await page.route(API + "/**", async route => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();

    if (url.pathname === "/api/credits/balance" && method === "GET") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ available_credits: currentBalance, reserved_credits: 0 })
      });
    }
    if (url.pathname === "/api/characters" && method === "GET") {
      return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
    }
    if (url.pathname === "/api/generation/image/estimate" && method === "POST") {
      const sufficient = currentBalance >= 7;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          quote_id: "00000000-0000-4000-8000-000000000002",
          estimated_cost_usd: 0.067,
          estimated_credits: 7,
          credit_price_version: "usd-cent-v1",
          available_credits: currentBalance,
          credits_sufficient: sufficient,
          can_generate: sufficient
        })
      });
    }
    if (url.pathname === "/api/generation/image" && method === "POST") {
      generationCalls += 1;
      currentBalance -= 7;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          asset_id: "test-image-asset",
          job_id: "test-image-job",
          credits_charged: 7
        })
      });
    }
    if (url.pathname === "/api/media/test-image-asset/preview" && method === "GET") {
      return route.fulfill({ status: 200, contentType: "image/png", body: PNG });
    }

    // Other page modules may make unrelated background calls. Keep them isolated
    // from every real backend and provider.
    return route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
  });

  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  await page.locator('button[data-view="create"]').click();
  return { browser, page, getGenerationCalls: () => generationCalls };
}

try {
  // 1. Anonymous users cannot submit image generation.
  {
    const { browser, page } = await openStudio({ authenticated: false });
    await page.waitForFunction(() => document.querySelector("#imageGenerationSubmit")?.disabled === true);
    assert.match(await page.locator("#imageGenerationFeedback").innerText(), /Войдите в аккаунт/i);
    await browser.close();
    console.log("PASS: unauthenticated image generation stays disabled");
  }

  // 2. Insufficient credits show the shortfall and never call generation.
  {
    const { browser, page, getGenerationCalls } = await openStudio({ authenticated: true, balance: 6 });
    await page.waitForFunction(() => document.querySelector("#imageGenerationSubmit")?.disabled === false);
    await page.waitForFunction(() => document.querySelector("#imageCreditWallet")?.textContent.includes("6 кредитов"));
    await page.locator("#imageGenerationPrompt").fill("A cinematic portrait in a softly lit creative studio.");
    await page.locator("#imageGenerationSubmit").click();
    await page.waitForFunction(() => document.querySelector("#imageGenerationFeedback")?.textContent.includes("не хватает 1"));
    assert.equal(getGenerationCalls(), 0, "generation endpoint must not be called when credits are insufficient");
    await browser.close();
    console.log("PASS: insufficient balance blocks generation without a provider call");
  }

  // 3. A sufficient test balance permits the mocked flow and refreshes the wallet.
  {
    const { browser, page, getGenerationCalls } = await openStudio({ authenticated: true, balance: 10 });
    await page.waitForFunction(() => document.querySelector("#imageGenerationSubmit")?.disabled === false);
    await page.waitForFunction(() => document.querySelector("#imageCreditWallet")?.textContent.includes("10 кредитов"));
    page.once("dialog", dialog => dialog.accept());
    await page.locator("#imageGenerationPrompt").fill("A cinematic portrait in a softly lit creative studio.");
    await page.locator("#imageGenerationSubmit").click();
    await page.waitForFunction(() => document.querySelector("#imageGenerationFeedback")?.textContent.includes("Списано 7 кредитов"));
    assert.equal(getGenerationCalls(), 1, "exactly one mocked generation request is expected");
    assert.equal(await page.locator("#imageGenerationPreview").isVisible(), true);
    await page.waitForFunction(() => document.querySelector("#imageCreditWallet")?.textContent.includes("3 кредитов"));
    await browser.close();
    console.log("PASS: mocked generation settles credits, shows preview, and refreshes balance");
  }

  console.log("All isolated image-wallet browser checks passed. No live Supabase or AI provider was contacted.");
} catch (error) {
  console.error(error);
  process.exitCode = 1;
}

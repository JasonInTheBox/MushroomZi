import { expect, test } from "@playwright/test";

const session = process.env.MUSHROOM_ZI_TEST_CHAT_SESSION;
test.skip(!session, "Requires an isolated signed test session and the private API");

test("recover a lost answer, follow up, reopen and explicitly delete", async ({ page }) => {
    test.setTimeout(240_000);
    await page.addInitScript(value => {
        if (location.origin === "http://127.0.0.1:4173") {
            localStorage.setItem("sb-127-auth-token", value);
        }
    }, session);
    await page.route("http://127.0.0.1:54321/**", route => route.fulfill({ json: [] }));
    const calls = [];
    const submissions = [];
    await page.route("http://127.0.0.1:18000/v1/conversations**", async route => {
        const request = route.request();
        const path = new URL(request.url()).pathname;
        calls.push(request.method() + " " + path);
        if (request.method() === "POST" && path.endsWith("/turns")) {
            submissions.push(request.postDataJSON().turnId);
            // Lose the first response after commit, then the next request before delivery.
            if (submissions.length === 2) return route.abort();
            if (submissions.length > 2) return route.continue();
            const response = await route.fetch({ timeout: 100_000 });
            expect(response.status()).toBe(200);
            return route.abort();
        }
        await route.continue();
    });
    await page.goto("/en/passage/analects.01.16");
    const ask = page.getByRole("region", { name: "Ask Mushroom Zi (private beta)" });
    const button = name => ask.getByRole("button", { name, exact: true });
    const first = "What should I focus on instead of worrying that others do not know me?";
    const followup = "Give one workplace example of that advice.";
    await ask.getByRole("textbox").fill(first);
    await button("Ask").click();
    await button("Retry").click({ timeout: 110_000 });
    await expect(ask.getByText(first, { exact: true })).toBeVisible();
    expect(calls.filter(c => c.startsWith("POST") && c.endsWith("/turns"))).toHaveLength(1);
    expect(calls.some(c => c.startsWith("GET") && c.includes("/turns/"))).toBeTruthy();
    await ask.getByRole("textbox").fill(followup);
    await button("Ask").click();
    await button("Retry").click();
    await expect(ask.getByText(followup, { exact: true })).toBeVisible({ timeout: 110_000 });
    await expect(ask.locator("blockquote")).toHaveCount(2);
    expect(submissions).toHaveLength(3);
    expect(submissions[1]).toBe(submissions[2]);
    expect(submissions[0]).not.toBe(submissions[1]);
    expect(calls).toContainEqual(expect.stringContaining("/turns/" + submissions[1]));
    await button("New thread").click();
    expect(calls.some(c => c.startsWith("DELETE"))).toBeFalsy();
    await page.reload();
    await button("Recent threads").click();
    const cid = calls.find(c => c.endsWith("/turns")).split("/").at(-2);
    await ask.getByRole("button", { name: " · " + cid.slice(0, 6) }).click();
    await expect(ask.getByText(first, { exact: true })).toBeVisible();
    await expect(ask.getByText(followup, { exact: true })).toBeVisible();
    await expect(ask.locator("blockquote")).toHaveCount(2);
    page.once("dialog", dialog => dialog.accept());
    await button("Delete thread").click();
    await expect(ask.getByText(first, { exact: true })).toHaveCount(0);
    await button("Recent threads").click();
    await expect(ask.getByText("No recent threads.")).toBeVisible();
});

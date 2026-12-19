import { expect, test } from "@playwright/test";

test("Legge search opens the English passage and its Chinese counterpart", async ({ page }) => {
    await page.goto("/");
    const search = page.getByRole("searchbox", { name: /Search the Analects/ });
    const query = "the way of the superior man is threefold";
    // The exported input can be visible before React attaches its change handler.
    await expect(async () => {
        await search.clear();
        await search.fill(query);
        await expect(page.getByRole("button", { name: /Clear search/ })).toBeEnabled({ timeout: 500 });
    }).toPass({ timeout: 10_000 });

    const first = page.getByRole("list", { name: /Search results/ }).getByRole("listitem").first();
    await expect(first).toContainText("James Legge");
    await first.getByRole("link", { name: "English", exact: true }).click();
    await expect(page).toHaveURL("/en/passage/analects.14.28");
    const translation = page.locator("section").filter({
        has: page.getByRole("heading", { name: "English translation" }),
    });
    await expect(translation).toContainText("James Legge");
    await expect(translation.getByRole("link", { name: /Book XIV, Chapter XXX\b/ })).toBeVisible();

    await page.getByRole("link", { name: "中文", exact: true }).click();
    await expect(page).toHaveURL("/zh/passage/analects.14.28");
    const original = page.getByRole("heading", { name: "原文", exact: true });
    await expect(original).toBeVisible();
    expect((await page.reload())?.ok()).toBe(true);
    await expect(original).toBeVisible();
});

test("supplemental 14.46 follows the manuscript order in both languages", async ({ page }) => {
    for (const lang of ["en", "zh"]) {
        const base = `/${lang}/passage/analects.14.`;
        await page.goto(base + "11");
        await page.locator(`a[href="${base}46"]`).click();
        await expect(page).toHaveURL(base + "46");
        await expect(page.getByText(/孟公綽/).first()).toBeVisible();
        await page.locator(`a[href="${base}12"]`).click();
        await expect(page).toHaveURL(base + "12");
    }
});

test("14.37 and 14.38 separate the retreats and the seven men", async ({ page }) => {
    expect((await page.goto("/en/passage/analects.14.37"))?.ok()).toBe(true);
    const translation = page.locator("section").filter({
        has: page.getByRole("heading", { name: "English translation" }),
    });
    await expect(translation).toContainText("James Legge");
    await expect(translation).toContainText("retire from the world");
    await expect(translation).not.toContainText("seven men");
    await page.goto("/en/passage/analects.14.38");
    await expect(translation).toContainText("seven men");
});

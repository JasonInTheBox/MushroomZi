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

test("14.37 opens directly with the retained Muller credit", async ({ page }) => {
    expect((await page.goto("/en/passage/analects.14.37"))?.ok()).toBe(true);
    const translation = page.locator("section").filter({
        has: page.getByRole("heading", { name: "English translation" }),
    });
    await expect(translation).toContainText("A. Charles Muller");
});

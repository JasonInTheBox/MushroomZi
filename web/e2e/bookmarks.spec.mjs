import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";
import { createClient } from "@supabase/supabase-js";

const adminKey = process.env.MUSHROOM_ZI_TEST_SUPABASE_ADMIN_KEY;
const passage = "/en/passage/analects.14.28";
const password = "Local-test-bookmarks-42";

test.skip(!adminKey, "Local Supabase fixture credentials are required");

test("private reader data persists across languages and stays isolated", async ({ page }) => {
    const saved = page.getByRole("region", { name: "Saved bookmarks" });
    const resume = page.getByRole("region", { name: "Continue reading" });
    const url = new URL(process.env.NEXT_PUBLIC_SUPABASE_URL);
    if (url.hostname !== "127.0.0.1" && url.hostname !== "localhost") {
        throw new Error("Bookmark fixtures require a local Supabase instance.");
    }
    const admin = createClient(url.origin, adminKey, {
        auth: { persistSession: false, autoRefreshToken: false },
    });
    const userIds = [];
    async function createReader() {
        const email = `bookmark-${randomUUID()}@example.com`;
        const { data, error } = await admin.auth.admin.createUser({
            email, password, email_confirm: true,
        });
        if (error) throw error;
        userIds.push(data.user.id);
        return email;
    }
    async function fillAccount(email) {
        await page.goto("/#account");
        await page.getByLabel("Email", { exact: true }).fill(email);
        await page.getByLabel("Password", { exact: true }).fill(password);
    }

    try {
        const first = `bookmark-${randomUUID()}@example.com`;
        const second = await createReader();
        await page.goto(passage);
        await expect(page.getByRole("link", { name: "Sign in to bookmark" })).toBeVisible();
        await expect(page.getByRole("link", { name: "Sign in to write a note" })).toBeVisible();
        await fillAccount(first);
        const signup = page.waitForResponse((response) =>
            new URL(response.url()).pathname === "/auth/v1/signup" && response.request().method() === "POST",
        );
        await page.getByRole("button", { name: "Create account" }).click();
        const response = await signup;
        expect(response.ok()).toBe(true);
        const { user, id } = await response.json();
        userIds.push(user?.id ?? id);
        await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
        await expect(saved.getByText("No saved bookmarks yet.")).toBeVisible();
        await expect(resume.getByText("Open a passage to start tracking your reading.")).toBeVisible();
        await page.goto(passage);
        await expect(page.getByText("Reading position saved.", { exact: true })).toBeVisible();
        await page.getByRole("textbox", { name: "Your note" }).fill("My first note on 14.28.");
        await page.getByRole("button", { name: "Save note" }).click();
        await expect(page.getByText("Note saved.", { exact: true })).toBeVisible();
        await page.getByRole("button", { name: "Save bookmark" }).click();
        await expect(page.getByRole("button", { name: "Remove bookmark" })).toBeVisible();
        await page.getByRole("link", { name: "Mushroom Zi 蘑菇子" }).click();
        const savedPassage = saved.getByRole("link", { name: "Analects 14.28 in English" });
        await expect(savedPassage).toBeVisible();
        await expect(saved.getByRole("link", { name: "論語 14.28（中文）" })).toBeVisible();
        await savedPassage.click();
        await expect(page).toHaveURL(new RegExp(`${passage}$`));
        await expect(page.getByRole("button", { name: "Remove bookmark" })).toBeVisible();
        await page.getByRole("link", { name: "中文", exact: true }).click();
        await expect(page.getByRole("button", { name: "移除書籤" })).toBeVisible();
        const chineseNote = page.getByRole("textbox", { name: "你的筆記" });
        await expect(chineseNote).toHaveValue("My first note on 14.28.");
        await chineseNote.fill("A revised note on 14.28.");
        await page.getByRole("button", { name: "儲存筆記" }).click();
        await expect(page.getByText("已儲存筆記。", { exact: true })).toBeVisible();
        await page.reload();
        await expect(chineseNote).toHaveValue("A revised note on 14.28.");
        await page.getByRole("button", { name: "移除書籤" }).click();
        await expect(page.getByRole("button", { name: "儲存書籤" })).toBeVisible();
        await page.getByRole("link", { name: "Mushroom Zi 蘑菇子" }).click();
        await expect(saved.getByText("No saved bookmarks yet.")).toBeVisible();
        await expect(savedPassage).toHaveCount(0);
        await page.goto("/zh/passage/analects.14.28");
        await page.getByRole("button", { name: "儲存書籤" }).click();
        await expect(page.getByRole("button", { name: "移除書籤" })).toBeVisible();
        await page.goto("/en/passage/analects.14.29");
        await page.getByRole("button", { name: "Save bookmark" }).click();
        await expect(page.getByRole("button", { name: "Remove bookmark" })).toBeVisible();
        await page.getByRole("link", { name: "中文", exact: true }).click();
        await expect(page.getByText("已儲存閱讀進度。", { exact: true })).toBeVisible();

        await page.goto("/#account");
        await expect(saved.getByRole("listitem")).toHaveText([/Analects 14\.29/, /Analects 14\.28/]);
        const resumeLink = resume.getByRole("link", { name: "Analects 14.29" });
        await expect(resumeLink).toHaveAttribute("href", "/zh/passage/analects.14.29");
        await page.reload();
        await resumeLink.click();
        await expect(page).toHaveURL(/\/zh\/passage\/analects\.14\.29$/);
        await page.goto("/#account");
        await page.getByRole("button", { name: "Sign out" }).click();
        await expect(saved).toHaveCount(0);
        await expect(resume).toHaveCount(0);
        await fillAccount(second);
        await page.getByRole("button", { name: "Sign in", exact: true }).click();
        await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
        await expect(saved.getByText("No saved bookmarks yet.")).toBeVisible();
        await expect(resume.getByText("Open a passage to start tracking your reading.")).toBeVisible();
        await page.goto(passage);
        await expect(page.getByRole("button", { name: "Save bookmark" })).toBeVisible();
        const note = page.getByRole("textbox", { name: "Your note" });
        await expect(note).toHaveValue("");

        await page.goto("/#account");
        await page.getByRole("button", { name: "Sign out" }).click();
        await fillAccount(first);
        await page.getByRole("button", { name: "Sign in", exact: true }).click();
        await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
        await page.goto(passage);
        await expect(note).toHaveValue("A revised note on 14.28.");
        page.once("dialog", (dialog) => dialog.accept());
        await page.getByRole("button", { name: "Delete note" }).click();
        await expect(page.getByText("Note deleted.", { exact: true })).toBeVisible();
        await page.reload();
        await expect(note).toHaveValue("");
    } finally {
        await Promise.all(userIds.map(async (id) => {
            const { error } = await admin.auth.admin.deleteUser(id);
            if (error) throw error;
        }));
    }
});

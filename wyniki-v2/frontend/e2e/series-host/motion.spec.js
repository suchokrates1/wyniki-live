import { expect, test } from '@playwright/test';

const open = async (page, hash) => {
  await page.goto(`/?lang=pl#${hash}`);
  await expect(page.locator('.rk-open').first()).toBeVisible();
};
const moving = (page, selector) => page.locator(selector).first().evaluate((el) => el.getAnimations({ subtree: true }).map((a) => a.animationName));

test.describe('with movement', () => {
  test.use({ contextOptions: { reducedMotion: 'no-preference' } });

  test('details unfold and fold, and are gone from the page afterwards', async ({ page }) => {
    await open(page, 'ranking/B1K');
    const button = page.locator('.rk-open').first();
    const row = page.locator('.rk-more-row');
    await button.click();
    await expect(button).toHaveAttribute('aria-expanded', 'true');
    await expect(row).toBeVisible();
    await expect.poll(() => row.evaluate((el) => el.getAnimations({ subtree: true }).length)).toBe(0);
    const height = (await row.boundingBox()).height;
    expect(height).toBeGreaterThan(60);
    // the click and the look at the row in one step: a round trip could outlast the fold
    const folding = await button.evaluate(async (el) => {
      el.click();
      await new Promise((done) => { requestAnimationFrame(() => requestAnimationFrame(done)); });
      const closing = document.querySelector('.rk-more-row');
      return { expanded: el.getAttribute('aria-expanded'), inert: closing?.inert, names: closing?.getAnimations({ subtree: true }).map((a) => a.animationName), height: closing?.getBoundingClientRect().height };
    });
    expect(folding).toMatchObject({ expanded: 'false', inert: true, names: ['fold'] });
    expect(folding.height, 'it folds from its full height, without a jump').toBeGreaterThan(height / 2);
    await expect(row).toHaveCount(0);
  });

  test('a new category and a new tab come in with movement', async ({ page }) => {
    await open(page, 'ranking/B1K');
    const names = await page.getByRole('button', { name: 'Mężczyźni B1' }).evaluate(async (el) => {
      el.click();
      await new Promise((done) => { requestAnimationFrame(() => requestAnimationFrame(done)); });
      return document.querySelector('.rk-full').getAnimations({ subtree: true }).map((a) => a.animationName);
    });
    expect(names).toContain('list-in');
    await page.evaluate(() => { window.seen = []; document.addEventListener('animationstart', (e) => window.seen.push(e.animationName)); });
    await page.locator('#tab-main-players').click();
    await expect.poll(() => page.evaluate(() => window.seen)).toContain('page-in');
  });
});

test('without movement nothing is animated and a closed row leaves at once', async ({ page }) => {
  await open(page, 'ranking/B1K');
  const button = page.locator('.rk-open').first();
  await button.click();
  await expect(page.locator('.rk-more-row')).toBeVisible();
  expect(await moving(page, '#panel-main-ranking')).toEqual([]);
  await button.click();
  await expect(page.locator('.rk-more-row')).toHaveCount(0);
});

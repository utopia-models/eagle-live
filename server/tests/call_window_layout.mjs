// Measures the call window in a real browser for test_call_window_layout.py: node call_window_layout.mjs <base url> [shot dir]
// Prints one JSON row per page and phone size. Exit 77: no Playwright (or no WebKit) on this machine.
import { createRequire } from "node:module";
import path from "node:path";

const [base, shots] = process.argv.slice(2);
let browser;
try {
  const require = createRequire(path.join(process.env.PLAYWRIGHT_NODE_MODULES || path.resolve("node_modules"), "_"));
  browser = await require("playwright").webkit.launch();
} catch (e) {
  console.log("no Playwright WebKit: " + String(e.message).split("\n")[0]);
  process.exit(77);
}

const rows = [];
for (const page of ["app.html?ui2=0", "app2.html"]) {
  for (const [width, height] of [[393, 659], [390, 844], ...(shots ? [[1440, 900]] : [])]) {
    const tab = await browser.newPage({ viewport: { width, height }, colorScheme: "dark" });
    await tab.goto(`${base}/ui/${page}`);
    await tab.waitForSelector("#callscards .card.cur");
    await tab.waitForTimeout(3000);   // the join banner and the next polls have landed
    const row = await tab.evaluate(() => {
      const box = e => e.getBoundingClientRect(), pane = box(document.querySelector("#callstr"));
      const cards = box(document.querySelector("#callscards")), card = box(document.querySelector("#callscards .card.cur"));
      // the part of each line its pane shows
      const seen = [...document.querySelectorAll("#callstr .ln")].map(el => ({ el, r: box(el) }))
        .map(l => ({ ...l, top: Math.max(l.r.top, pane.top), bottom: Math.min(l.r.bottom, pane.bottom) })).filter(l => l.bottom - l.top > 1);
      const covered = seen.filter(l => !l.el.contains(document.elementFromPoint(l.r.left + l.r.width / 2, (l.top + l.bottom) / 2))).map(l => l.el.textContent);
      const last = seen.at(-1);
      return { sideBySide: card.left >= pane.right - 1, cardBottom: card.bottom, cardsBottom: cards.bottom, lineTop: seen[0]?.top, paneHeight: pane.height,
               lines: seen.length, covered, lastWhole: !!last && last.el === last.el.parentElement.lastElementChild && last.r.bottom <= pane.bottom + 1 };
    });
    if (shots) await tab.screenshot({ path: `${shots}/${page.startsWith("app2") ? "app2" : "app"}-${width}x${height}.png` });
    rows.push({ page, width, height, ...row });
    await tab.close();
  }
}
await browser.close();
console.log(JSON.stringify(rows));

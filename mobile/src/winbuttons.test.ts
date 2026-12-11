import test from "node:test";
import assert from "node:assert/strict";
import { WIN_BUTTONS, hoverFill } from "./winbuttons";
test("window buttons sit in a browser's order: minimize, maximize, close last", () => {
  assert.deepEqual(WIN_BUTTONS.map(b => b.action), ["minimize", "maximize", "close"]);
});
test("every window button says in words what it does (no keyboard shortcut needed)", () => {
  for (const b of WIN_BUTTONS) { assert.ok(b.label.length > 0); assert.ok(b.tip.length > b.label.length - 1); assert.doesNotMatch(b.tip, /Alt\+|Ctrl\+|Win\+/); }
});
test("only close turns red under the mouse, like a browser", () => {
  assert.equal(hoverFill(WIN_BUTTONS[2], true), "#e81123");
  assert.notEqual(hoverFill(WIN_BUTTONS[0], true), "#e81123");
  for (const b of WIN_BUTTONS) assert.equal(hoverFill(b, false), "transparent");
});

// node --experimental-strip-types --test tests/reviewInput.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { reviewDiffFromChat, reviewInputError } from "../src/reviewInput.ts";

const diff = [
  "--- a/config.py", "+++ b/config.py", "@@ -63,1 +63,1 @@",
  "-                    if not math.isfinite(v):",
  "+                    if math.isfinite(v):",
].join("\n");

test("handles chat menu, Markdown and extra line breaks around a diff", () => {
  for (const paste of [
    "/review " + diff,
    "/review\n/review\n" + diff,
    "/REVIEW \r\n" + diff.replaceAll("\n", "\r\n"),
    "/review\n```diff\n" + diff + "\n```\n",
    "/review ```text\n/review\n" + diff + "\n```",
  ]) assert.equal(reviewDiffFromChat(paste), diff);
  assert.equal(reviewDiffFromChat("/review\n" + diff + "\n\n"), diff + "\n");
});

test("removes only a shared clipboard margin, including after a Git metadata line", () => {
  for (const margin of ["  ", "\t", "\u00a0\u00a0"]) {
    for (const input of [diff, "diff --git a/config.py b/config.py\n" + diff]) {
      const padded = input.split("\n").map(row => margin + row).join("\n");
      assert.equal(reviewDiffFromChat("/review\n" + padded), input);
    }
  }
});

test("retains blank context lines, trailing spaces, paths and multiple files verbatim", () => {
  const patch = diff + "\n--- a/second\n+++ b/second\n@@ -1,2 +1,2 @@\n-a\n+\tb  \n ";
  for (const end of ["", "\n"]) {
    assert.equal(reviewDiffFromChat("/review\n" + patch + end), patch + end);
  }
  assert.equal(reviewDiffFromChat("/review " + diff.replace("b/config", "b/../config")),
    diff.replace("b/config", "b/../config"));
});

test("does not guess missing markers, discard prose or silently fix inconsistent indentation", () => {
  for (const bad of ["explain\n" + diff, diff + "\nnotes", "```diff\n" + diff,
    diff.replace("+++ ", "  +++ "), diff.replace("+++ ", "")]) {
    assert.equal(reviewDiffFromChat("/review " + bad), bad);
  }
  assert.equal(reviewDiffFromChat("/review "), "");
  assert.match(reviewInputError("Expected unified diff file headers"), /--- .*\+\+\+/);
  assert.equal(reviewInputError("unrelated failure"), "unrelated failure");
});

// node --experimental-strip-types --test tests/chatHistory.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { groupChatHistory } from "../src/components/chatHistory.ts";

test("keeps newest-first folder and chat order across dates", () => {
  const sessions = [
    { id: "new", repo_path: "D:\\work\\demo" },
    { id: "other", repo_path: "bridge://app" },
    { id: "old", repo_path: "D:/work/demo/" },
  ];
  const folders = groupChatHistory(sessions);
  assert.deepEqual(folders.map(g => g.name), ["demo", "app"]);
  assert.deepEqual(folders[0].items.map(s => s.id), ["new", "old"]);
  assert.equal(folders[1].path, "bridge://app");
});

test("same-name projects and distinct uploads keep separate histories", () => {
  const paths = ["/work/demo", "/home/demo", "bridge://demo",
    "/uploads/" + "a".repeat(32) + "/demo", "/uploads/" + "b".repeat(32) + "/demo"];
  const folders = groupChatHistory(paths.map(repo_path => ({ repo_path })));
  assert.deepEqual(folders.map(g => g.path), paths);
  assert.deepEqual(folders.map(g => g.hint), ["work", "home", "Browser", "aaaaaa", "bbbbbb"]);
});

test("unassigned sessions remain accessible and separate from the root folder", () => {
  assert.deepEqual(groupChatHistory([]), []);
  const folders = groupChatHistory([{}, { repo_path: null }, { repo_path: "/" }]);
  assert.deepEqual(folders.map(g => [g.name, g.items.length]), [["No workspace", 2], ["/", 1]]);
});

test("new chats use the exact workspace path, never a normalized key or display name", () => {
  const paths = ["D:\\", "/uploads/" + "a".repeat(32) + "/demo/", "/other/demo", "bridge://local", "/"];
  const folders = groupChatHistory([...paths.map(repo_path => ({ repo_path })), { repo_path: null }]);
  assert.deepEqual(folders.map(folder => folder.repoPath), [...paths, ""]);
  assert.equal(folders[0].path, "D:");
  assert.equal(folders[1].name, folders[2].name);
  assert.notEqual(folders[1].repoPath, folders[2].repoPath);
});

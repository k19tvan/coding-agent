import assert from "node:assert/strict";
import test from "node:test";
import { FileChangedError, readLocalText, saveLocalText } from "../src/browserEdit.ts";
import { canEditLocalText } from "../src/repoUpload.ts";

const allowed = text => canEditLocalText("src/demo.ts", text);

function localFile(original) {
  const file = {
    contents: Buffer.from(original),
    aborted: false,
    async getFile() { return new File([file.contents], "demo.ts"); },
    async createWritable() {
      let staged;
      return {
        async write(bytes) { staged = Buffer.from(bytes); file.afterWrite?.(); },
        async close() { file.contents = staged; },
        async abort() { file.aborted = true; },
      };
    },
  };
  return file;
}

test("local saves preserve UTF-8 BOM, CRLF and Vietnamese text across saves", async () => {
  const file = localFile("\uFEFFa\r\n");
  const opened = await readLocalText(file, allowed);
  assert.equal(opened.content, "\uFEFFa\n");
  const saved = await saveLocalText(file, opened.edit_version, "xin chào\n", allowed);
  assert.equal(file.contents.toString(), "\uFEFFxin chào\r\n");
  assert.equal(saved.size, file.contents.length);
  assert.equal(saved.edit_version, (await readLocalText(file, allowed)).edit_version);
  await saveLocalText(file, saved.edit_version, "", allowed);
  assert.equal(file.contents.toString(), "\uFEFF");
});

test("a change before or during Save never commits stale bytes", async () => {
  const file = localFile("x");
  const { edit_version } = await readLocalText(file, allowed);
  file.afterWrite = () => { file.contents = Buffer.from("another editor"); };
  await assert.rejects(saveLocalText(file, edit_version, "y", allowed), FileChangedError);
  assert.ok(file.aborted);
  await assert.rejects(saveLocalText(file, edit_version, "z", allowed), FileChangedError);
  assert.equal(file.contents.toString(), "another editor");
});

test("cancelling the workspace while writing discards the staged change", async () => {
  const file = localFile("a");
  const { edit_version } = await readLocalText(file, allowed);
  const controller = new AbortController();
  file.afterWrite = () => controller.abort();
  await assert.rejects(saveLocalText(file, edit_version, "b", allowed, controller.signal));
  assert.ok(file.aborted);
  assert.equal(file.contents.toString(), "a");
});

test("restricted paths and unsupported content are read-only", async () => {
  for (const path of ["../test", "src/../main.ts", ".env", ".git/config", "text.key", "/hello"]) {
    assert.equal(canEditLocalText(path, "hello"), false);
  }
  for (const text of ["a\r\nb\n", "a\r", "a\0b", "a".repeat(524289), Buffer.from([255])]) {
    assert.equal((await readLocalText(localFile(text), allowed)).edit_version, null);
  }
  const file = localFile("text");
  const { edit_version } = await readLocalText(file, allowed);
  for (const text of ["a\0b", "a".repeat(524289), 'password="' + "synthetic".repeat(2) + '"']) {
    await assert.rejects(saveLocalText(file, edit_version, text, allowed));
    assert.equal(file.contents.toString(), "text");
  }
});

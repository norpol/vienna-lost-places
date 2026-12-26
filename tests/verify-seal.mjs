// Owner-only offline check. Never expose keys or record contents in diagnostics.
import { webcrypto } from "node:crypto";
import { readFile, readdir, stat } from "node:fs/promises";
import assert from "node:assert/strict";
const root = "work/sealed-input/";
const dir = "docs/locked/";
const secret = "work/vienna-viewer-key.txt";
assert.equal((await stat(secret)).mode & 0o077, 0);
const bytes = Buffer.from((await readFile(secret, "utf8")).trim(), "hex");
assert.equal(bytes.length, 32);
const key = await webcrypto.subtle.importKey("raw", bytes, "AES-GCM", false, [
  "decrypt",
]);
bytes.fill(0);
const files = JSON.parse(await readFile("work/sealed-files.json", "utf8"));
assert.deepEqual((await readdir(dir)).sort(), files.sort());
const ivs = new Set();
async function open(name) {
  assert.ok(files.includes(name));
  const data = await readFile(dir + name);
  assert.ok(data.equals(await readFile("web/public/locked/" + name)));
  const iv = data.subarray(0, 12);
  ivs.add(iv.toString("hex"));
  const algorithm = {
    name: "AES-GCM",
    iv,
    additionalData: new TextEncoder().encode("vienna-v1/" + name),
  };
  const payload = data.subarray(12);
  const dec = await webcrypto.subtle.decrypt(algorithm, key, payload);
  if (name === "index.bin") {
    payload[0] ^= 1;
    await assert.rejects(webcrypto.subtle.decrypt(algorithm, key, payload), {
      name: "OperationError",
    });
  }
  return Buffer.from(dec);
}
const { records, version } = JSON.parse((await open("index.bin")).toString());
const source = JSON.parse(await readFile(root + "index.json", "utf8"));
assert.equal(records.length, source.length);
const batches = new Map();
for (const [i, r] of records.entries()) {
  const [name, offset, length] = r.image;
  delete r.image;
  assert.ok(JSON.stringify(r) === JSON.stringify(source[i]));
  assert.ok(name.startsWith(version + "-"));
  if (!batches.has(name)) batches.set(name, []);
  batches.get(name).push({ i, offset, length });
}
for (const [name, rows] of batches) {
  const block = await open(name);
  let at = 0;
  for (const { i, offset, length } of rows.sort(
    (a, b) => a.offset - b.offset,
  )) {
    assert.equal(at, offset);
    const image = block.subarray(at, at + length);
    assert.ok(image.subarray(8, 12).toString() === "WEBP");
    assert.ok(image.equals(await readFile(root + i + ".webp")));
    at += length;
  }
  assert.equal(at, block.length);
}
assert.equal(ivs.size, files.length);
console.log(
  "Verified",
  records.length,
  "records and image sequences across",
  files.length,
  "encrypted files.",
);

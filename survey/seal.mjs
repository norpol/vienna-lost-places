// Run from the repository root. The static key never enters the web build.
import { randomBytes, randomInt, webcrypto } from "node:crypto";
import { mkdir, readFile, writeFile, chmod } from "node:fs/promises";
const local = "work/sealed-input/",
  output = "work/sealed-site/";
const keyfile = "work/vienna-viewer-key.txt";
const encoder = new TextEncoder();
const records = JSON.parse(await readFile(local + "index.json", "utf8"));
if (!records.length) throw Error("Empty catalogue");
await mkdir(output, { recursive: true });
if (process.argv.includes("--initialize")) {
  await writeFile(keyfile, randomBytes(32).toString("hex") + "\n", {
    flag: "wx",
    mode: 0o600,
  });
}
await chmod(keyfile, 0o600);
const hex = (await readFile(keyfile, "utf8")).trim();
if (!/^[a-f0-9]{64}$/.test(hex)) throw Error("Invalid local key file");
const key = await webcrypto.subtle.importKey(
  "raw",
  Buffer.from(hex, "hex"),
  "AES-GCM",
  false,
  ["encrypt"],
);
const version = randomBytes(8).toString("hex");
async function seal(name, data) {
  const iv = randomBytes(12);
  const additionalData = encoder.encode("vienna-v1/" + name);
  const encrypted = await webcrypto.subtle.encrypt(
    { name: "AES-GCM", iv, additionalData },
    key,
    data,
  );
  await writeFile(
    output + name,
    Buffer.concat([iv, new Uint8Array(encrypted)]),
  );
}
const shuffled = records.map((_, i) => i);
for (let i = shuffled.length - 1; i > 0; i--) {
  const j = randomInt(i + 1);
  [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
}
const packages = [];
for (let start = 0; start < shuffled.length; start += 100) {
  const images = [];
  const name = version + "-" + packages.length + ".bin";
  let offset = 0;
  for (const i of shuffled.slice(start, start + 100)) {
    const bytes = await readFile(local + i + ".webp");
    if (bytes.subarray(8, 12).toString() !== "WEBP")
      throw Error("Expected WebP");
    records[i].image = [name, offset, bytes.length];
    images.push(bytes);
    offset += bytes.length;
  }
  await seal(name, Buffer.concat(images));
  packages.push(name);
}
await seal("index.bin", encoder.encode(JSON.stringify({ version, records })));
await writeFile(
  "work/sealed-files.json",
  JSON.stringify([...packages, "index.bin"]),
);
console.log(records.length, "records in", packages.length, "encrypted batches");

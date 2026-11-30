import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { createServer } from "node:http";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import extension from "../index.ts";
import { uploadExactBytes } from "../upload.ts";

const FIXTURE = Buffer.from([
  0xef, 0xbb, 0xbf, 0x23, 0x20, 0x41, 0x0d, 0x0a, 0x42, 0x0d, 0x0a, 0xff,
]);
const EXPECTED_SHA256 = "d95fc992c600e925ae90923a4e087048fbcda2c71eb2ba186afbd1dd46e67289";

test("uploadExactBytes sends the independent original bytes unchanged", async () => {
  assert.equal(createHash("sha256").update(FIXTURE).digest("hex"), EXPECTED_SHA256);
  let received: Buffer | undefined;
  let headers: Record<string, string | string[] | undefined> | undefined;
  const server = createServer((request, response) => {
    const chunks: Buffer[] = [];
    request.on("data", (chunk: Buffer) => chunks.push(chunk));
    request.on("end", () => {
      received = Buffer.concat(chunks);
      headers = request.headers;
      response.writeHead(200, { "content-type": "application/json" });
      response.end(
        JSON.stringify({
          upload_id: "opaque-upload",
          source_id: "runbook-source",
          filename: "runbook.md",
          sha256: EXPECTED_SHA256,
          size: FIXTURE.length,
          reused: false,
        }),
      );
    });
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const address = server.address();
    assert(address && typeof address === "object");
    const receipt = await uploadExactBytes({
      baseUrl: `http://127.0.0.1:${address.port}`,
      token: "synthetic-not-a-credential",
      sourceId: "runbook-source",
      filename: "runbook.md",
      retryKey: "retry-fixture",
      bytes: FIXTURE,
    });
    assert(received !== undefined);
    assert.deepEqual(received, FIXTURE);
    assert.equal(createHash("sha256").update(received).digest("hex"), EXPECTED_SHA256);
    assert.equal(headers?.["content-type"], "application/octet-stream");
    assert.equal(headers?.["x-lumio-source-id"], "runbook-source");
    assert.equal(headers?.["x-lumio-filename"], "runbook.md");
    assert.equal(headers?.["x-lumio-retry-key"], "retry-fixture");
    assert.equal(receipt.sha256, EXPECTED_SHA256);
  } finally {
    // Do not leave the fixture's keep-alive connection open after the check.
    server.closeAllConnections();
    server.close();
  }
});

async function withServer(
  reply: (received: Buffer) => [number, object],
  run: (baseUrl: string) => Promise<void>,
) {
  const server = createServer((request, response) => {
    const chunks: Buffer[] = [];
    request.on("data", (chunk: Buffer) => chunks.push(chunk));
    request.on("end", () => {
      const [status, body] = reply(Buffer.concat(chunks));
      response.writeHead(status, { "content-type": "application/json" });
      response.end(JSON.stringify(body));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const address = server.address();
    assert(address && typeof address === "object");
    await run(`http://127.0.0.1:${address.port}`);
  } finally {
    server.closeAllConnections();
    server.close();
  }
}

test("uploadExactBytes streams a file by path with the exact bytes", async () => {
  const dir = await mkdtemp(join(tmpdir(), "lumio-upload-"));
  try {
    const path = join(dir, "runbook.md");
    await writeFile(path, FIXTURE);
    await withServer(
      (received) => {
        assert.deepEqual(received, FIXTURE);
        return [200, { upload_id: "u", source_id: "s", filename: "runbook.md", sha256: EXPECTED_SHA256, size: FIXTURE.length, reused: false }];
      },
      async (baseUrl) => {
        const receipt = await uploadExactBytes({
          baseUrl, token: "synthetic-not-a-credential", sourceId: "s",
          filename: "runbook.md", retryKey: "k", path,
        });
        assert.equal(receipt.sha256, EXPECTED_SHA256);
      },
    );
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test("/workspace-upload sends a file over 25 MiB and shows the server's source_too_large refusal", async () => {
  const dir = await mkdtemp(join(tmpdir(), "lumio-upload-"));
  const limit = 25 * 1024 * 1024;
  const server = createServer((request, response) => {
    let total = 0;
    let answered = false;
    request.on("data", (chunk: Buffer) => {
      total += chunk.length;
      if (total > limit && !answered) {
        answered = true;
        response.writeHead(413, { "content-type": "application/json" });
        response.end(JSON.stringify({ error: "original exceeds the 25 MiB limit", code: "source_too_large" }));
      }
    });
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const env = { ...process.env };
  try {
    await writeFile(join(dir, "big.md"), Buffer.alloc(limit + 1024 * 1024, 0x61));
    const address = server.address();
    assert(address && typeof address === "object");
    Object.assign(process.env, {
      LUMIO_WORKSPACE_URL: `http://127.0.0.1:${address.port}`,
      LUMIO_WORKSPACE_AUTH_MODE: "local-token",
      LUMIO_WORKSPACE_API_TOKEN: "synthetic-not-a-credential",
      LUMIO_WORKSPACE_ALLOWED_MODELS: "test/model",
      LUMIO_WORKSPACE_DISCLOSURE_GUARD: "enforce",
    });
    let handler: ((args: string, ctx: unknown) => Promise<void>) | undefined;
    const pi = {
      registerMcpServer() {},
      on() {},
      appendEntry() {},
      sendUserMessage() {},
      registerCommand(name: string, command: { handler: typeof handler }) {
        if (name === "workspace-upload") handler = command.handler;
      },
    };
    extension(pi as never);
    const notes: string[] = [];
    const ctx = {
      cwd: dir,
      model: { provider: "test", id: "model" },
      ui: { setStatus() {}, notify: (message: string) => notes.push(message) },
    };
    assert(handler);
    await handler("s big.md", ctx);
    assert.deepEqual(notes, ["workspace upload failed (413): original exceeds the 25 MiB limit"]);
  } finally {
    for (const key of Object.keys(process.env)) if (!(key in env)) delete process.env[key];
    Object.assign(process.env, env);
    server.closeAllConnections();
    server.close();
    await rm(dir, { recursive: true, force: true });
  }
});

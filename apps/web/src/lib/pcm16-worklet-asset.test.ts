import { existsSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const webRoot = resolve(dirname(fileURLToPath(import.meta.url)), "../..");

describe("PCM16 capture worklet production asset", () => {
  it("keeps a JavaScript AudioWorklet in public/, not an HTML document", () => {
    const workletPath = resolve(webRoot, "public/pcm16-capture-worklet.js");
    expect(existsSync(workletPath)).toBe(true);

    const source = readFileSync(workletPath, "utf8");
    expect(source).not.toMatch(/<!DOCTYPE html>/i);
    expect(source).not.toMatch(/<html/i);
    expect(source).toContain('registerProcessor("retaivo-pcm16-capture"');
    expect(source).toContain("class RetaivoPcm16CaptureProcessor");
  });

  it("serves the worklet as JavaScript in nginx instead of the SPA fallback", () => {
    const nginx = readFileSync(resolve(webRoot, "nginx.conf"), "utf8");
    expect(nginx).toContain("location = /pcm16-capture-worklet.js");
    expect(nginx).toContain("default_type application/javascript");
    expect(nginx).toContain("try_files $uri =404");
  });

  it("copies public/ into the production image before Vite build", () => {
    const dockerfile = readFileSync(resolve(webRoot, "Dockerfile"), "utf8");
    expect(dockerfile).toContain("COPY public ./public");
    expect(dockerfile).toMatch(/COPY public \.\/public[\s\S]*RUN npm run build/);
  });
});

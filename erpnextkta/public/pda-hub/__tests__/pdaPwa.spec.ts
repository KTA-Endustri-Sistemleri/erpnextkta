import fs from "node:fs";
import path from "node:path";
import { describe, it, expect, vi } from "vitest";
import { registerPdaServiceWorker } from "../pda-hub.bundle.js";

const pdaHubDir = path.resolve(__dirname, "..");
const iconsDir = path.join(pdaHubDir, "icons");

describe("PDA PWA", () => {
  it("registers the service worker with /pda-sw.js and scope /pda", async () => {
    const registration = { scope: "/pda" };
    const register = vi.fn().mockResolvedValue(registration);

    const result = await registerPdaServiceWorker({
      serviceWorker: { register },
    } as unknown as Navigator);

    expect(register).toHaveBeenCalledTimes(1);
    expect(register).toHaveBeenCalledWith("/pda-sw.js", { scope: "/pda" });
    expect(result).toBe(registration);
  });

  it("returns null when serviceWorker is unavailable", () => {
    expect(registerPdaServiceWorker(null)).toBeNull();
    expect(registerPdaServiceWorker({} as Navigator)).toBeNull();
    expect(
      registerPdaServiceWorker({
        serviceWorker: {},
      } as unknown as Navigator)
    ).toBeNull();
  });

  it("catches rejected service worker registration without throwing", async () => {
    const register = vi.fn().mockRejectedValue(new Error("SW failed"));

    const result = await registerPdaServiceWorker({
      serviceWorker: { register },
    } as unknown as Navigator);

    expect(register).toHaveBeenCalledWith("/pda-sw.js", { scope: "/pda" });
    expect(result).toBeNull();
  });

  it("has valid manifest.webmanifest and all required icon files on disk", () => {
    const manifestPath = path.join(pdaHubDir, "manifest.webmanifest");
    const raw = fs.readFileSync(manifestPath, "utf-8");
    const manifest = JSON.parse(raw);

    expect(manifest.id).toBe("/pda");
    expect(manifest.start_url).toBe("/pda");
    expect(manifest.scope).toBe("/pda");
    expect(manifest.display).toBe("standalone");
    expect(manifest.name).toBe("KTA Depo Terminali");
    expect(manifest.short_name).toBe("KTA PDA");
    expect(manifest.description).toBe("KTA Endüstri Sistemleri Depo El Terminali");

    expect(Array.isArray(manifest.icons)).toBe(true);
    const has192 = manifest.icons.some(
      (icon: { sizes?: string }) => icon.sizes === "192x192"
    );
    const has512 = manifest.icons.some(
      (icon: { sizes?: string }) => icon.sizes === "512x512"
    );
    const hasMaskable = manifest.icons.some(
      (icon: { purpose?: string }) => icon.purpose === "maskable"
    );

    expect(has192).toBe(true);
    expect(has512).toBe(true);
    expect(hasMaskable).toBe(true);

    for (const icon of manifest.icons as Array<{ src: string }>) {
      const fileName = path.basename(icon.src);
      const iconPath = path.join(iconsDir, fileName);
      expect(fs.existsSync(iconPath)).toBe(true);
    }

    const extraExpectedFiles = [
      "apple-touch-icon.png",
      "favicon-32.png",
      "kta-logo-dark.png",
      "kta-logo-light.png",
    ];
    for (const fileName of extraExpectedFiles) {
      expect(fs.existsSync(path.join(iconsDir, fileName))).toBe(true);
    }
  });

  it("defines centralized safe-area and dark topbar tokens and uses them in PDA shell components", () => {
    const bundleCss = fs.readFileSync(path.join(pdaHubDir, "pda-hub.bundle.css"), "utf-8");
    expect(bundleCss).toContain("--pda-safe-top: env(safe-area-inset-top, 0px)");
    expect(bundleCss).toContain("--pda-topbar-bg: #1e293b");

    const pdaHubAppPath = path.join(pdaHubDir, "PdaHubApp.vue");
    const pdaHubAppSource = fs.readFileSync(pdaHubAppPath, "utf-8");
    expect(pdaHubAppSource.split("\n").length).toBeLessThanOrEqual(500);

    const componentPaths = [
      pdaHubAppPath,
      path.join(pdaHubDir, "components", "PdaMenuDrawer.vue"),
      path.join(pdaHubDir, "components", "PinLockScreen.vue"),
      path.join(pdaHubDir, "components", "PdaOverlays.vue"),
    ];

    for (const filePath of componentPaths) {
      const content = fs.readFileSync(filePath, "utf-8");
      expect(content).toContain("var(--pda-safe-top");
    }
  });
});

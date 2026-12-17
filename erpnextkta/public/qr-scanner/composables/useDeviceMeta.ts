import type { ClientMeta } from "../types";

function getStorage(): Storage | undefined {
  try {
    if (typeof window !== "undefined" && window.localStorage) {
      return window.localStorage;
    }
    if (typeof localStorage !== "undefined") {
      return localStorage;
    }
  } catch {
    return undefined;
  }
  return undefined;
}

function getNavigator(): any {
  if (typeof window !== "undefined" && window.navigator) {
    return window.navigator;
  }
  return typeof navigator !== "undefined" ? navigator : {};
}

export function getOrCreateDeviceUUID(): string | null {
  const KEY = "qr_scanner_device_uuid";
  try {
    const storage = getStorage();
    if (!storage) return null;
    let id = storage.getItem(KEY);
    if (!id) {
      id = "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
        const r = (Math.random() * 16) | 0;
        const v = c === "x" ? r : (r & 0x3) | 0x8;
        return v.toString(16);
      });
      storage.setItem(KEY, id);
    }
    return id;
  } catch {
    return null;
  }
}

export function deriveDeviceModelFromUA(): string {
  const ua = String(getNavigator().userAgent || "");
  const os = /Windows NT/i.test(ua)
    ? "Windows"
    : /Mac OS X/i.test(ua)
      ? "macOS"
      : /Android/i.test(ua)
        ? "Android"
        : /iPhone|iPad|iOS/i.test(ua)
          ? "iOS"
          : /Linux/i.test(ua)
            ? "Linux"
            : "Other";

  if (os === "Android") {
    const m = ua.match(/Android [^;]*;?\s*([^;)]*?)\s+Build\//i);
    if (m && m[1]) return `Android ${m[1].trim()}`;
  }
  if (os === "iOS") {
    if (/iPad/i.test(ua)) return "iPad";
    if (/iPhone/i.test(ua)) return "iPhone";
    return "iOS Device";
  }
  const br = /Edg\//.test(ua)
    ? "Edge"
    : /Chrome\//.test(ua) && !/Chromium/.test(ua)
      ? "Chrome"
      : /Safari\//.test(ua) && !/Chrome\//.test(ua)
        ? "Safari"
        : /Firefox\//.test(ua)
          ? "Firefox"
          : "Browser";
  return `${os} ${br}`;
}

export async function getHighEntropyModelIfAny(): Promise<string | null> {
  try {
    const ua: any = getNavigator().userAgentData;
    if (ua && ua.getHighEntropyValues) {
      const res = await ua.getHighEntropyValues(["platform", "model"]);
      if (res && res.model) return res.model;
    }
  } catch {
    // High-entropy UA hints unavailable
  }
  return null;
}

export function getOrCreateDeviceLabel(): string | null {
  const KEY = "qr_device_label";
  try {
    const storage = getStorage();
    if (!storage) return null;
    let label = storage.getItem(KEY);
    if (label) return label;
    const model = deriveDeviceModelFromUA() || "Device";
    const short = (getOrCreateDeviceUUID() || "xxxxxxxx").slice(0, 8);
    label = `${model.replace(/\s+/g, "-")}-${short}`;
    storage.setItem(KEY, label);
    return label;
  } catch {
    return null;
  }
}

export function collectClientMeta(cachedModel?: string | null): ClientMeta {
  const nav = getNavigator();
  const scr: any = typeof window !== "undefined" ? window.screen || {} : {};
  return {
    input_method: "USB Scanner",
    device_uuid: getOrCreateDeviceUUID(),
    device_label: getOrCreateDeviceLabel(),
    device_vendor: nav.vendor || null,
    device_model: cachedModel || deriveDeviceModelFromUA(),
    client_platform: nav.platform || null,
    client_lang: nav.language || null,
    client_hw_threads:
      typeof nav.hardwareConcurrency === "number"
        ? nav.hardwareConcurrency
        : null,
    client_screen:
      scr && scr.width && scr.height ? `${scr.width}x${scr.height}` : null,
    client_user_agent: nav.userAgent || null,
  };
}

export async function ensureBackgroundModel(): Promise<string | null> {
  let cached: string | null = null;
  const storage = getStorage();
  try {
    const saved = storage?.getItem("qr_device_model_he");
    if (saved) cached = saved;
  } catch {
    // Ignore storage read failure
  }
  try {
    const ua: any = getNavigator().userAgentData;
    if (ua?.getHighEntropyValues) {
      const res = await ua.getHighEntropyValues(["platform", "model"]);
      if (res?.model) {
        cached = res.model;
        try {
          storage?.setItem("qr_device_model_he", res.model);
        } catch {
          // Ignore storage write failure
        }
      }
    }
  } catch {
    // Ignore UA client hints error
  }
  return cached;
}

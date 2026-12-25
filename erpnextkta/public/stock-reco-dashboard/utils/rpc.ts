export function callRpc<T = any>(method: string, args: Record<string, any> = {}): Promise<T> {
  return new Promise((resolve, reject) => {
    frappe.call({
      method,
      args,
      quiet: true,
      callback: (r: { message?: T }) => {
        if ((window as any).frappe) (window as any).frappe.messages = [];
        resolve(r.message as T);
      },
      error: (err: any) => {
        if ((window as any).frappe) (window as any).frappe.messages = [];
        reject(err);
      },
    });
  });
}

export function extractError(err: any, fallback: string): string {
  if (!err) return fallback;
  if (typeof err === "string") return err;
  if (err._server_messages) {
    try {
      const parsed = JSON.parse(err._server_messages);
      if (Array.isArray(parsed) && parsed.length) {
        const msgs = parsed
          .map((x: any) => {
            if (typeof x !== "string") return x?.message || String(x);
            try { return JSON.parse(x)?.message || x; } catch { return x; }
          })
          .filter(Boolean);
        if (msgs.length) return msgs.join(" ");
      }
    } catch { /* fallback */ }
  }
  return err.message || fallback;
}

function isDeveloperMode() {
  return typeof window !== "undefined" && Boolean(window?.frappe?.boot?.developer_mode);
}

export function devLog(...args) {
  if (isDeveloperMode()) {
    console.log(...args);
  }
}

export function devDebug(...args) {
  if (isDeveloperMode()) {
    console.debug(...args);
  }
}

function isDeveloperMode(): boolean {
    return (
        typeof window !== "undefined" &&
        Boolean((window as any)?.frappe?.boot?.developer_mode)
    );
}

export function devLog(...args: unknown[]): void {
    if (isDeveloperMode()) {
        console.log(...args);
    }
}

export function devDebug(...args: unknown[]): void {
    if (isDeveloperMode()) {
        console.debug(...args);
    }
}

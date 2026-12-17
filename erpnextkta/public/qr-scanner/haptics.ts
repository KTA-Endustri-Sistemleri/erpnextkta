export function beep(freq = 660, ms = 120): void {
  try {
    const win: any = typeof window !== "undefined" ? window : globalThis;
    const AudioCtx = win.AudioContext || win.webkitAudioContext;
    if (!AudioCtx) return;
    const audio = new AudioCtx();
    const osc = audio.createOscillator();
    const gain = audio.createGain();
    osc.connect(gain);
    gain.connect(audio.destination);
    osc.frequency.value = freq;
    osc.start();
    setTimeout(() => {
      try {
        osc.stop();
        audio.close();
      } catch {
        // Ignore audio cleanup errors on teardown
      }
    }, ms);
  } catch {
    // Audio feedback is best-effort only
  }
}

export function vibrate(ms = 60): void {
  try {
    const nav: any =
      typeof navigator !== "undefined"
        ? navigator
        : typeof window !== "undefined"
          ? window.navigator
          : undefined;
    nav?.vibrate?.(ms);
  } catch {
    // Vibration feedback is best-effort only
  }
}

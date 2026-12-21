let context: AudioContext | null = null;

/** Browsers allow sound only after the page has been clicked. Returns whether it is allowed now. */
export async function allowSound(): Promise<boolean> {
  context ??= new AudioContext();
  if (context.state === "suspended") await Promise.race([context.resume(), wait(200)]);
  return context.state === "running";
}

export function playAlarm(urgent: boolean): void {
  if (context?.state !== "running") return;
  const tones = urgent ? [880, 660, 880, 660, 880, 660] : [660, 660];
  tones.forEach((frequency, n) => {
    if (!context) return;
    const start = context.currentTime + n * 0.3;
    const oscillator = context.createOscillator();
    const volume = context.createGain();
    oscillator.frequency.value = frequency;
    volume.gain.setValueAtTime(0.0001, start);
    volume.gain.exponentialRampToValueAtTime(0.4, start + 0.02);
    volume.gain.exponentialRampToValueAtTime(0.0001, start + 0.27);
    oscillator.connect(volume).connect(context.destination);
    oscillator.start(start);
    oscillator.stop(start + 0.3);
  });
}

function wait(ms: number): Promise<void> {
  return new Promise((done) => window.setTimeout(done, ms));
}

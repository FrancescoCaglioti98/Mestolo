/**
 * Sound and vibration of a timer that rings (PIANO.md §4.10). Best effort: a browser
 * without Web Audio or vibration simply stays silent (the timer still shows "Fatto").
 */

let context: AudioContext | null = null;

function audio(): AudioContext | null {
  try {
    context ??= new AudioContext();
    return context;
  } catch {
    return null;
  }
}

/**
 * Call on a tap (e.g. "start the timer"): browsers let a page play sound only after a
 * user gesture, so the audio is unlocked here and can ring later by itself.
 */
export function unlockAlarm(): void {
  void audio()?.resume().catch(() => undefined);
}

/** Three short beeps and a vibration. */
export function ringAlarm(): void {
  try {
    navigator.vibrate?.([300, 150, 300, 150, 300]);
  } catch {
    // no vibration on this device
  }
  const ctx = audio();
  if (ctx === null) return;
  try {
    for (let beep = 0; beep < 3; beep += 1) {
      const start = ctx.currentTime + beep * 0.45;
      const oscillator = ctx.createOscillator();
      const gain = ctx.createGain();
      oscillator.frequency.value = 880;
      gain.gain.setValueAtTime(0.25, start);
      gain.gain.exponentialRampToValueAtTime(0.001, start + 0.35);
      oscillator.connect(gain).connect(ctx.destination);
      oscillator.start(start);
      oscillator.stop(start + 0.35);
    }
  } catch {
    // audio not available
  }
}

/** Read a text aloud with the browser's Hebrew voice (round 3; used by the tablet screens). Nothing shows when the
 * browser has no speech synthesis. */
import { useEffect, useState } from "react";

export function ReadAloud({ text }: { text: string }) {
  const [on, setOn] = useState(false);
  useEffect(() => () => { if (on) window.speechSynthesis?.cancel(); }, [on]);
  if (typeof window === "undefined" || !("speechSynthesis" in window) || !text) return null;
  const stop = () => { window.speechSynthesis.cancel(); setOn(false); };
  const play = () => {
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text); u.lang = "he-IL"; u.rate = 0.9;
    u.onend = () => setOn(false); u.onerror = () => setOn(false);
    window.speechSynthesis.speak(u); setOn(true);
  };
  return on
    ? <button type="button" className="s2-ghost sm s2-reading-aloud" aria-live="polite" onClick={stop}><span aria-hidden="true">⏹</span> מקריא… עצירה</button>
    : <button type="button" className="s2-ghost sm" onClick={play}><span aria-hidden="true">🔊</span> הקראה</button>;
}

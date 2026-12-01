/** Back to the home page ("/"): the screen that chooses teacher, join, practice or monitor.
 *  `light` is for pages on the light background (picker pages); the default sits on a dark bar. */
export function HomeLink({ light = false }: { light?: boolean }) {
  return (
    <a className={`home-link ${light ? "light" : ""}`} href="/" aria-label="חזרה לעמוד הראשי">
      <span aria-hidden="true">→</span> עמוד ראשי
    </a>
  );
}

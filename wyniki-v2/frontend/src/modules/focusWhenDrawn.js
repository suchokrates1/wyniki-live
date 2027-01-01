/** What was just asked for is drawn a few steps later, so try each frame, for about a second at most. */
export function focusWhenDrawn(find, { onFocus = null, preventScroll = false } = {}, tries = 60) {
  const target = find();
  target?.focus({ preventScroll });
  if (target && document.activeElement === target) onFocus?.();
  else if (tries > 0) requestAnimationFrame(() => focusWhenDrawn(find, { onFocus, preventScroll }, tries - 1));
}

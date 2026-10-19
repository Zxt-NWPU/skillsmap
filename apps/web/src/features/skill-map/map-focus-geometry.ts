/** Layout coordinates, independent of camera scale and the orb's rotation. */
export function orbOffset(node: HTMLElement, orb: HTMLElement) {
  let x = orb.offsetLeft + orb.offsetWidth / 2;
  let y = orb.offsetTop + orb.offsetHeight / 2;
  let parent = orb.offsetParent as HTMLElement | null;
  while (parent && parent !== node) {
    x += parent.offsetLeft;
    y += parent.offsetTop;
    parent = parent.offsetParent as HTMLElement | null;
  }
  return { x, y };
}

/** The canvas already avoids desktop sidebars. On small screens a detail sheet
 * overlays it, so use the remaining visible rectangle rather than window centre.
 */
export function visibleMapRect(surface: HTMLElement, occluders: HTMLElement[]) {
  const bounds = surface.getBoundingClientRect();
  let left = Math.max(0, bounds.left),
    right = Math.min(innerWidth, bounds.right);
  let top = Math.max(0, bounds.top),
    bottom = Math.min(innerHeight, bounds.bottom);
  for (const element of occluders) {
    const rect = element.getBoundingClientRect();
    const horizontal = Math.min(right, rect.right) - Math.max(left, rect.left);
    const vertical = Math.min(bottom, rect.bottom) - Math.max(top, rect.top);
    if (horizontal <= 0 || vertical <= 0) continue;
    if (horizontal > (right - left) * 0.6 && rect.top > top + 70)
      bottom = Math.min(bottom, rect.top - 12);
    else if (horizontal > (right - left) * 0.6 && rect.bottom < bottom - 70)
      top = Math.max(top, rect.bottom + 12);
    else if (vertical > (bottom - top) * 0.6 && rect.left > left + 100)
      right = Math.min(right, rect.left - 12);
    else if (vertical > (bottom - top) * 0.6 && rect.right < right - 100)
      left = Math.max(left, rect.right + 12);
  }
  return {
    x: (left + right) / 2 - bounds.left,
    y: (top + bottom) / 2 - bounds.top,
    width: right - left,
    height: bottom - top,
  };
}

export const focusEase = (t: number) =>
  t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;

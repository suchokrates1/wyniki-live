/**
 * The match editor opens as a bubble beside the match: a double click or Enter on a match on
 * the board or among the unassigned. One click only selects. Escape closes it and gives the
 * focus back to the match.
 */

const POPOVER_WIDTH = 320;
const GAP = 10;
const MARGIN = 8;

/** Where the bubble goes: right of the match, or left of it when the right side has no room. */
export function popoverPlacement(anchor, size, viewport) {
  const width = size.width || POPOVER_WIDTH;
  const height = size.height || 0;
  let side = 'right';
  let left = anchor.right + GAP;
  if (left + width > viewport.width - MARGIN) {
    side = 'left';
    left = anchor.left - GAP - width;
  }
  left = Math.max(MARGIN, Math.min(left, viewport.width - width - MARGIN));
  const top = Math.max(MARGIN, Math.min(anchor.top - MARGIN, viewport.height - height - MARGIN));
  // the arrow points at the match's top edge, inside the bubble
  const arrow = Math.max(16, Math.min(anchor.top - top + 18, Math.max(16, height - 24)));
  return { left: Math.round(left), top: Math.round(top), side, arrow: Math.round(arrow) };
}

export function createOfficePlanningPopoverView() {
  return {
    planningPopoverOpen: false,
    planningPopoverStyle: '',
    planningPopoverSide: 'right',
    planningMenuOpen: false,

    planningPopoverShown() {
      return this.planningPopoverOpen && this.planningOpenCardId != null && this.planningOpenCardId !== '';
    },

    planningCardElement(id) {
      if (id == null) return null;
      const key = String(id).replace(/"/g, '');
      return document.querySelector(`[data-schedule-entry][data-schedule-id="${key}"], [data-unassigned-entry][data-schedule-id="${key}"]`);
    },

    /** One click selects a match; with the bubble open it moves the bubble to that match. */
    selectPlanningCard(entry) {
      const id = this.autoEntryId(entry);
      if (!this.planningPopoverShown()) this.planningPopoverOpen = false;
      if (this.planningPopoverShown()) {
        if (String(this.planningOpenCardId) !== String(id)) this.openPlanningPopover(entry);
        return;
      }
      this.togglePlanningCard(entry);
    },

    openPlanningPopover(entry) {
      if (this.autoKeptInPreview?.(entry)) return;
      const id = this.autoEntryId(entry);
      if (String(this.planningOpenCardId) !== String(id)) this.planningInspectorDirtyId = null;
      this.planningOpenCardId = id;
      this.planningPopoverOpen = true;
      this.planningMenuOpen = false;
      this.$nextTick?.(() => {
        this.placePlanningPopover();
        const popover = document.querySelector('[data-planning-popover]');
        const first = popover?.querySelector('input:not([disabled]), select:not([disabled])') || popover?.querySelector('button');
        first?.focus({ preventScroll: true });
      });
    },

    closePlanningPopover(returnFocus = false) {
      if (!this.planningPopoverOpen) return;
      const id = this.planningOpenCardId;
      this.planningPopoverOpen = false;
      if (returnFocus) this.$nextTick?.(() => this.planningCardElement(id)?.focus({ preventScroll: true }));
    },

    /**
     * A click outside closes the bubble, unless it lands on another match (that one opens) or the
     * match has changes not saved yet: those close only with Escape or "Zamknij".
     */
    onPlanningPopoverOutside(event) {
      if (!this.planningPopoverShown()) return;
      if (event?.target?.closest?.('[data-schedule-entry], [data-unassigned-entry]')) return;
      if (this.planningInspectorDirtyId != null && String(this.planningInspectorDirtyId) === String(this.planningOpenCardId)) return;
      this.closePlanningPopover(false);
    },

    placePlanningPopover() {
      if (!this.planningPopoverShown()) return;
      const anchor = this.planningCardElement(this.planningOpenCardId);
      const popover = document.querySelector('[data-planning-popover]');
      if (!anchor || !popover) return;
      const place = popoverPlacement(
        anchor.getBoundingClientRect(),
        { width: popover.offsetWidth || POPOVER_WIDTH, height: popover.offsetHeight },
        { width: window.innerWidth, height: window.innerHeight },
      );
      this.planningPopoverSide = place.side;
      this.planningPopoverStyle = `left: ${place.left}px; top: ${place.top}px; --office-pop-arrow: ${place.arrow}px;`;
    },
  };
}

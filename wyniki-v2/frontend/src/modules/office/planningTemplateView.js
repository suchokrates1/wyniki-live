/** Planning board expressions that used to live in office.html attributes. */
export function createOfficePlanningTemplateView() {
  return {
    autoLabeledGridTicks() {
      return this.autoGridTicks().filter((item) => item.label);
    },

    planningCourtLabel(court) {
      return court.name || court.kort_id;
    },

    dropPlanningOnCell(cell) {
      this.planningDropCell = null;
      this.onAutoDropAt(cell.courtId, cell.time);
    },

    dropPlanningOnBlock(block) {
      this.planningDropCell = null;
      this.onAutoDropAt(block.courtId, block.time);
    },

    endPlanningDrag() {
      this.autoDragId = null;
      this.planningDropCell = null;
    },

    planningDrawerToggleLabel() {
      return this.planningDrawerCollapsed ? this.ot('planning.drawerExpand') : this.ot('planning.collapse');
    },

    planningDrawerDropzone() {
      return this.autoDragId && !this.autoIsUnplacedEntry(this.planningDraggedEntry());
    },

    planningDrawerTabSelected(tab) {
      return this.planningDrawerCategoryKey() === tab.key;
    },

    planningBlockNotes(block) {
      return String(block.entry.notes_public || '').trim();
    },

    markPlanningInspectorDirty(entry) {
      this.planningEditRevision++;
      this.planningInspectorDirtyId = this.autoEntryId(entry);
    },

    syncPlanningInspector(el, nextTick) {
      this.trackPlanningInspector(this.planningOpenCardId, el);
      void this.planningSchedule;
      void this.autoProposal;
      nextTick(() => this.placePlanningPopover());
    },

    closePlanningMenuOnEscape(refs) {
      if (this.planningMenuOpen) {
        this.planningMenuOpen = false;
        refs.planningMoreButton.focus();
      }
    },
  };
}

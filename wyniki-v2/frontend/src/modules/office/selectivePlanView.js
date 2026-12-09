/** Auto-placement of chosen categories only, with courts kept for a category. */

/** Category without the group/phase suffix: "B4 Men — Grupa A" -> "B4 Men". */
export function selectiveCategoryRoot(name) {
  return String(name || '').split(' — ')[0].trim();
}

/** Matches the planner may still move: not played, not live, not scored. */
export function selectiveIsOpen(entry) {
  const status = String(entry?.status || '').toLowerCase();
  return !entry?.match_id && !['completed', 'in_progress', 'live'].includes(status);
}

/** [{ label, count }] of the categories with open matches, in board order. */
export function selectiveCategories(schedule) {
  const counts = new Map();
  for (const entry of schedule || []) {
    const label = selectiveCategoryRoot(entry?.category_name || entry?.group_name);
    if (!label) continue;
    const count = counts.get(label) || 0;
    counts.set(label, count + (selectiveIsOpen(entry) ? 1 : 0));
  }
  return [...counts.entries()]
    .filter(([, count]) => count > 0)
    .sort(([left], [right]) => left.localeCompare(right, 'pl', { numeric: true }))
    .map(([label, count]) => ({ label, count }));
}

/** The request body: chosen labels, and kept courts of chosen categories only. */
export function selectiveRequest(categories, courtsByCategory) {
  const chosen = [...new Set((categories || []).map(String).filter(Boolean))];
  const kept = {};
  for (const label of chosen) {
    const courts = (courtsByCategory?.[label] || []).map(String).filter(Boolean);
    if (courts.length) kept[label] = courts;
  }
  return { categories: chosen, category_court_ids: kept };
}

export function createOfficeSelectivePlanView() {
  return {
    selectivePlanOpen: false,
    selectivePlanChosen: [],
    selectivePlanCourts: {},
    selectivePlanMode: 'day',
    selectivePlanError: '',
    selectivePlanReturnFocus: null,

    selectivePlanCategoryList() {
      return selectiveCategories(this.planningSchedule);
    },

    openSelectivePlan(event) {
      const saved = this.autoConfig?.selective_plan || {};
      const known = new Set(this.selectivePlanCategoryList().map((item) => item.label));
      const courtIds = new Set((this.autoCourts || []).map((court) => String(court.kort_id)));
      const savedChosen = (Array.isArray(saved.categories) ? saved.categories : []).filter((label) => known.has(label));
      this.selectivePlanChosen = this.selectivePlanChosen.filter((label) => known.has(label));
      if (!this.selectivePlanChosen.length) this.selectivePlanChosen = savedChosen;
      const savedCourts = saved.category_court_ids && typeof saved.category_court_ids === 'object' ? saved.category_court_ids : {};
      const courts = {};
      for (const label of known) {
        const list = this.selectivePlanCourts[label] || savedCourts[label] || [];
        courts[label] = list.map(String).filter((id) => courtIds.has(id));
      }
      this.selectivePlanCourts = courts;
      this.selectivePlanError = '';
      this.selectivePlanReturnFocus = event?.currentTarget || null;
      this.selectivePlanOpen = true;
      this.$nextTick?.(() => document.querySelector('[data-selective-plan] input')?.focus());
    },

    closeSelectivePlan() {
      this.selectivePlanOpen = false;
      const target = this.selectivePlanReturnFocus;
      this.selectivePlanReturnFocus = null;
      if (target && typeof target.focus === 'function') this.$nextTick?.(() => target.focus());
    },

    selectivePlanIsChosen(label) {
      return this.selectivePlanChosen.includes(label);
    },

    selectivePlanToggle(label, checked) {
      const chosen = new Set(this.selectivePlanChosen);
      if (checked) chosen.add(label);
      else chosen.delete(label);
      this.selectivePlanChosen = this.selectivePlanCategoryList().map((item) => item.label).filter((item) => chosen.has(item));
      this.selectivePlanError = '';
    },

    selectivePlanAllChosen() {
      const list = this.selectivePlanCategoryList();
      return list.length > 0 && list.every((item) => this.selectivePlanChosen.includes(item.label));
    },

    selectivePlanToggleAll(checked) {
      this.selectivePlanChosen = checked ? this.selectivePlanCategoryList().map((item) => item.label) : [];
      this.selectivePlanError = '';
    },

    selectivePlanHasCourt(label, courtId) {
      return (this.selectivePlanCourts[label] || []).includes(String(courtId));
    },

    selectivePlanToggleCourt(label, courtId, checked) {
      const current = new Set(this.selectivePlanCourts[label] || []);
      if (checked) current.add(String(courtId));
      else current.delete(String(courtId));
      const order = (this.autoCourts || []).map((court) => String(court.kort_id));
      this.selectivePlanCourts = { ...this.selectivePlanCourts, [label]: order.filter((id) => current.has(id)) };
    },

    selectivePlanCourtSummary(label) {
      const ids = this.selectivePlanCourts[label] || [];
      if (!ids.length) return this.ot('planning.selectiveAnyCourt');
      return ids.map((id) => {
        const court = (this.autoCourts || []).find((item) => String(item.kort_id) === id);
        return court?.name || id;
      }).join(', ');
    },

    selectivePlanMatchCount() {
      return this.selectivePlanCategoryList()
        .filter((item) => this.selectivePlanChosen.includes(item.label))
        .reduce((sum, item) => sum + item.count, 0);
    },

    selectivePlanDayLabel() {
      const days = this.planningTournamentDays?.() || [];
      const index = days.indexOf(this.autoDayDate);
      return index >= 0 && this.planningDayLabel ? this.planningDayLabel(this.autoDayDate, index) : (this.autoDayDate || '');
    },

    /**
     * The kept match (left out of the proposal) that a proposed match would overlap on its court
     * and day, or null. A proposal must not be approved on top of a match it does not move.
     */
    autoKeptClash(entry) {
      if (!this.autoIsPreview?.() || !entry?.court_id || !entry.scheduled_time) return null;
      const proposed = new Set((this.autoProposal || []).map((item) => String(this.autoEntryId(item))));
      const from = this.autoTimeMinutes(entry.scheduled_time);
      const to = from + this.autoEntryMinutes(entry);
      return (this.planningSchedule || []).find((kept) => {
        if (proposed.has(String(this.autoEntryId(kept)))) return false;
        if (String(kept.court_id) !== String(entry.court_id) || kept.day_date !== entry.day_date || !kept.scheduled_time) return false;
        const start = this.autoTimeMinutes(kept.scheduled_time);
        return start < to && from < start + this.autoEntryMinutes(kept);
      }) || null;
    },

    async submitSelectivePlan() {
      if (!this.selectivePlanChosen.length) {
        this.selectivePlanError = this.ot('planning.selectiveNoneChosen');
        return;
      }
      const extra = selectiveRequest(this.selectivePlanChosen, this.selectivePlanCourts);
      this.closeSelectivePlan();
      await this.autoGenerate(this.selectivePlanMode === 'all' ? 'all' : 'day', extra);
      if (this.autoConfig) this.autoConfig = { ...this.autoConfig, selective_plan: extra };
    },
  };
}

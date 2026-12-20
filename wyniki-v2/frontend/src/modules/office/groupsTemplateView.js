/** Groups view expressions that used to live in office.html attributes. */
export function createOfficeGroupsTemplateView() {
  return {
    planningActiveCategories() {
      return this.tournamentCategories.filter((c) => c.is_active !== 0);
    },

    planningCategoriesSummary() {
      return this.planningActiveCategories()
        .map((c) => this.officeDisplayLabel(c.label) + ' ' + this.autoCategoryMinutes(c) + ' ' + this.ot('planning.min'))
        .join(' · ');
    },

    planningCategoriesReady() {
      return this.tournamentCategories.length && !this.categorySetupOpen;
    },

    planningCategorySetupFieldsOpen() {
      return this.categorySetupOpen && this.tournamentCategories.length;
    },

    planningAssignGroupsLabel() {
      return this.planningSelectedCategoryIsDoubles()
        ? (Number(this.planningGroupCount || 1) === 1 ? this.ot('planning.assignAllTeams') : this.ot('planning.autoAssignTeams'))
        : (Number(this.planningGroupCount || 1) === 1 ? this.ot('planning.assignAll') : this.ot('planning.autoAssign'));
    },

    planningCategoryFilterOnClass() {
      return this.planningCategoryFilterEnabled ? 'bg-emerald-600 text-white' : 'bg-white text-slate-600 hover:bg-slate-50';
    },

    planningCategoryFilterOffClass() {
      return !this.planningCategoryFilterEnabled ? 'bg-emerald-600 text-white' : 'bg-white text-slate-600 hover:bg-slate-50';
    },
  };
}

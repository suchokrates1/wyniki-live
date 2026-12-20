/** Header and rail expressions that used to live in office.html attributes. */
export function createOfficeHeaderView() {
  return {
    officeTournamentDisplayName() {
      return this.tournamentMeta?.name || this.dashboard?.tournament?.name || this.ot('hero.defaultTitle');
    },

    officeRailStepClass(step) {
      return ['is-' + step.state, this.activeTab === step.view ? 'is-active' : ''];
    },

    officeRailStepCurrent(step) {
      return this.activeTab === step.view ? 'page' : null;
    },

    openOfficeRailView(view, event) {
      void this.openOfficeView(view);
      if (event.detail > 0) this.officeRailResting = true;
    },

    officeRailToolItems() {
      return this.officeViewItems().filter((entry) => entry.id === 'history' || entry.id === 'quickinfo' || entry.id === 'streams');
    },

    officeRailToolClass(item) {
      return { 'is-active': this.activeTab === item.id };
    },

    officeRailToolCurrent(item) {
      return this.activeTab === item.id ? 'page' : null;
    },

    refreshOfficeDashboard() {
      this.loadDashboard();
      if (this.officeViewUsesPlanningData()) this.loadOfficePlanningData();
    },

    officePathNextChips() {
      return this.officePathNext()?.chips || [];
    },

    officePathNextShowsCta() {
      return this.officePathNext()?.action || (this.officePathNext()?.view && this.officePathNext()?.view !== this.activeTab);
    },
  };
}

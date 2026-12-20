// Schedule markup helpers. Loop values (`match`, `day`, `group`, `category`)
// are arguments so Alpine still reads reactive state while the attribute runs.

export function createScheduleAttrView() {
  return {
    scheduleDateTime(match, key) {
      return match.day_date + 'T' + match[key];
    },

    scheduleShiftParen(match) {
      return '(' + this.scheduleShiftLabel(match) + ')';
    },

    scheduleLinkGoText(match, scope) {
      const link = this.scheduleLink(match, scope);
      return link.kind === 'live' ? '· ' + this.scheduleLinkText(link) + ' ›' : '›';
    },

    scheduleGroupIsActive(day, group) {
      return this.scheduleActiveGroupId(day) === group.id;
    },

    scheduleGroupTabIndex(day, group) {
      return this.scheduleGroupIsActive(day, group) ? 0 : -1;
    },

    scheduleGroupCaption(day, group) {
      return this.formatScheduleDate(day.date) + ', ' + group.title;
    },

    tournamentScheduleCatId(day, category) {
      return 'tournament-schedule-cat-' + day.date + '-' + category.name.replace(/\s+/g, '-');
    },

    tournamentScheduleCaption(day, category) {
      return this.formatScheduleDate(day.date) + ', ' + this.translateCategory(category.name);
    },
  };
}

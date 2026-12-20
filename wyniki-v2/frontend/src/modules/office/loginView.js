/** Login chrome that used to live in office.html attributes. */
export function createOfficeLoginView() {
  return {
    officeTournamentActiveChipClass() {
      return this.tournamentMeta.active ? 'office-chip-group' : 'office-chip-neutral';
    },

    officeTournamentActiveLabel() {
      return this.tournamentMeta.active ? this.ot('login.activeTournament') : this.ot('login.inactivePreview');
    },
  };
}

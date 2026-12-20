import { publicApi } from '../api/publicApi.js';
import { formatScheduleShift, scheduleHasShift, scheduleTimeSpeech } from './schedule.js';
import { createScheduleAttrView } from './scheduleAttrView.js';

/**
 * The live court forecast on the public schedule: the planned time struck through,
 * the estimate under it with "(+30 min)", and the same as one sentence for screen readers.
 */
export function createScheduleShiftView() {
  return {
    ...createScheduleAttrView(),
    scheduleHasShift(match) {
      return scheduleHasShift(match);
    },

    scheduleShiftLabel(match) {
      return formatScheduleShift(match?.time_shift_minutes);
    },

    scheduleShiftKind(match) {
      return Number(match?.time_shift_minutes) > 0 ? 'later' : 'earlier';
    },

    scheduleTimeSpeech(match) {
      return scheduleTimeSpeech(match, this.scheduleText());
    },

    /**
     * Pick up new start-time estimates while matches are being played, at most once a minute.
     * Quiet on purpose: no loading state and no live-region announcement, so a screen
     * reader is not interrupted every minute; a failed refresh keeps what is on screen.
     */
    async refreshScheduleQuietly() {
      const now = Date.now();
      if (this._scheduleQuietRefreshing || now - (this._scheduleFetchedAt || 0) < 60000) return;
      this._scheduleQuietRefreshing = true;
      try {
        const data = await publicApi.getActiveSchedule();
        if (data) this.scheduleData = data;
        this._scheduleFetchedAt = Date.now();
      } catch { /* keep the last schedule */ } finally {
        this._scheduleQuietRefreshing = false;
      }
    },
  };
}

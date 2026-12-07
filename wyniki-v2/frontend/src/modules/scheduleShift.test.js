import assert from 'node:assert/strict';
import test from 'node:test';

import { formatScheduleShift, scheduleHasShift, scheduleTimeSpeech } from './schedule.js';

const labels = {
  timeTbd: 'godzina do potwierdzenia',
  plannedTime: 'planowo {time}',
  shiftLater: 'później o {minutes} min',
  shiftEarlier: 'wcześniej o {minutes} min',
};

test('a fixture without a forecast is not shifted and reads as its planned time', () => {
  const match = { scheduled_time: '14:00' };
  assert.equal(scheduleHasShift(match), false);
  assert.equal(scheduleTimeSpeech(match, labels), '14:00');
});

test('a delay reads as the new time, the planned one, and how much later', () => {
  const match = { scheduled_time: '14:00', estimated_time: '14:30', time_shift_minutes: 30 };
  assert.equal(scheduleHasShift(match), true);
  assert.equal(formatScheduleShift(30), '+30 min');
  assert.equal(scheduleTimeSpeech(match, labels), '14:30, planowo 14:00, później o 30 min');
});

test('an earlier start uses a real minus sign and says "earlier"', () => {
  const match = { scheduled_time: '14:00', estimated_time: '13:15', time_shift_minutes: -45 };
  assert.equal(formatScheduleShift(-45), '−45 min');
  assert.equal(scheduleTimeSpeech(match, labels), '13:15, planowo 14:00, wcześniej o 45 min');
});

test('no planned time means no shift, whatever the payload says', () => {
  assert.equal(scheduleHasShift({ estimated_time: '10:00', time_shift_minutes: 20 }), false);
  assert.equal(scheduleTimeSpeech({}, labels), 'godzina do potwierdzenia');
});

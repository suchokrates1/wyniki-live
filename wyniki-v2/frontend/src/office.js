import Alpine from 'alpinejs';
import { ignoreCancelledAlpineTransitions } from './shared/alpineTransitions.js';
import { mergeAdminModules } from './admin/merge.js';
import { createOfficeI18n } from './i18n/officeI18n.js';
import { createOfficeCoreView } from './modules/office/coreView.js';
import { createOfficeMatchesView } from './modules/office/matchesView.js';
import { createOfficeNotificationsView } from './modules/office/notificationsView.js';
import { createOfficePlayersView } from './modules/office/playersView.js';
import { createOfficeQuickInfoView } from './modules/office/quickInfoView.js';
import { createOfficeStreamsView } from './modules/office/streamsView.js';
import { createOfficeScheduleView } from './modules/office/scheduleView.js';
import { createOfficeAutoScheduleView } from './modules/office/autoScheduleView.js';
import { createOfficeForecastView } from './modules/office/forecastView.js';
import { createOfficeSseView } from './modules/office/sseView.js';
import { createOfficePathView } from './modules/office/officePathView.js';
import { createOfficeDrawsView } from './modules/office/drawsView.js';
import officeLoginHtml from './modules/office/login.html?raw';
import officeHeaderNavHtml from './modules/office/headerNav.html?raw';
import officeHeaderBarHtml from './modules/office/headerBar.html?raw';
import officePlanningHtml from './modules/office/planning.html?raw';
import officePlanningToolbarHtml from './modules/office/planningToolbar.html?raw';
import officePlanningBoardHtml from './modules/office/planningBoard.html?raw';
import officeGroupsHtml from './modules/office/groups.html?raw';
import officeGroupsHeadHtml from './modules/office/groupsHead.html?raw';
import officeGroupsSetupHtml from './modules/office/groupsSetup.html?raw';
import officeGroupsDrawHtml from './modules/office/groupsDraw.html?raw';
import officeDrawsPanelHtml from './modules/office/drawsPanel.html?raw';
import officeStreamsHtml from './modules/office/streams.html?raw';
import officeQuickInfoHtml from './modules/office/quickInfo.html?raw';
import officeHistoryHtml from './modules/office/history.html?raw';
import officeProgressHtml from './modules/office/progress.html?raw';
import officeKnockoutHtml from './modules/office/knockout.html?raw';
import officeMatchEditorHtml from './modules/office/matchEditor.html?raw';
import { createOfficeSelectivePlanView } from './modules/office/selectivePlanView.js';
import { createOfficePlanningPopoverView } from './modules/office/planningPopoverView.js';
import officeSelectivePlanHtml from './modules/office/selectivePlanModal.html?raw';
import { createOfficeScheduleNotesView } from './modules/office/scheduleNotesView.js';
import { createOfficeKnockoutBoardView } from './modules/office/knockoutBoardView.js';
import { createOfficeTourView } from './modules/office/tourView.js';
import { createOfficeLoginView } from './modules/office/loginView.js';
import { createOfficeHeaderView } from './modules/office/headerView.js';
import { createOfficePlanningTemplateView } from './modules/office/planningTemplateView.js';
import { createOfficeGroupsTemplateView } from './modules/office/groupsTemplateView.js';
import { registerAnalyticsConsent } from './consent/banner.js';
import './styles/fonts.css';
import './main.css';
import './styles/office.css';
import './styles/tailwind-office.css';

window.Alpine = Alpine;
registerAnalyticsConsent(Alpine);

function mountOfficePartial(id, html) {
  const slot = document.getElementById(id);
  if (slot) slot.outerHTML = html.trim();
}

function fillOfficeSlot(html, id, partial) {
  return html.replace(`<div id="${id}"></div>`, partial.trim());
}

mountOfficePartial('office-login', officeLoginHtml);
mountOfficePartial('office-header-nav', officeHeaderNavHtml);
mountOfficePartial('office-header-bar', officeHeaderBarHtml);
mountOfficePartial('office-planning', fillOfficeSlot(
  fillOfficeSlot(officePlanningHtml, 'office-planning-toolbar', officePlanningToolbarHtml),
  'office-planning-board',
  officePlanningBoardHtml,
));
mountOfficePartial('office-groups', fillOfficeSlot(
  fillOfficeSlot(
    fillOfficeSlot(officeGroupsHtml, 'office-groups-head', officeGroupsHeadHtml),
    'office-groups-setup',
    officeGroupsSetupHtml,
  ),
  'office-groups-draw',
  officeGroupsDrawHtml,
));
mountOfficePartial('office-streams', officeStreamsHtml);
mountOfficePartial('office-quickinfo', officeQuickInfoHtml);
mountOfficePartial('office-history', officeHistoryHtml);
mountOfficePartial('office-progress', officeProgressHtml);
mountOfficePartial('office-knockout', officeKnockoutHtml);
mountOfficePartial('office-match-editor', officeMatchEditorHtml);
const officeDrawsSlot = document.getElementById('office-draws-panel');
if (officeDrawsSlot) officeDrawsSlot.outerHTML = officeDrawsPanelHtml.trim();
const officeSelectiveSlot = document.getElementById('office-selective-plan');
if (officeSelectiveSlot) officeSelectiveSlot.outerHTML = officeSelectivePlanHtml.trim();

// Preserve getters (isAuthenticated, officeMatches, …) — object spread would freeze them.
Alpine.data('officeApp', () => mergeAdminModules(
  createOfficeI18n(),
  createOfficeCoreView(),
  createOfficeLoginView(),
  createOfficeHeaderView(),
  createOfficePlanningTemplateView(),
  createOfficeGroupsTemplateView(),
  createOfficeSseView(),
  createOfficeNotificationsView(),
  createOfficeQuickInfoView(),
  createOfficeStreamsView(),
  createOfficeMatchesView(),
  createOfficeAutoScheduleView(),
  createOfficeSelectivePlanView(),
  createOfficePlanningPopoverView(),
  createOfficeForecastView(),
  createOfficeScheduleView(),
  createOfficePlayersView(),
  createOfficePathView(),
  createOfficeDrawsView(),
  createOfficeScheduleNotesView(),
  createOfficeKnockoutBoardView(),
  createOfficeTourView(),
));

ignoreCancelledAlpineTransitions();
Alpine.start();

// Named replacements for public-page Alpine attributes that assembled strings
// or chose among nested translations. The templates call these during evaluation.

import { brandedText } from './seriesBrand.js';

export function createPublicAttrView() {
  return {
    syncPublicDocumentChrome() {
      const title = this.tr().pageTitle || '{site} - live scores';
      document.title = brandedText(title);
      document.documentElement.lang = this.tr().htmlLang || this.lang || 'pl';
    },

    darkModeToggleLabel() {
      return this.darkMode
        ? (this.tr().darkModeTooltip?.light || 'Zmień na tryb jasny')
        : (this.tr().darkModeTooltip?.dark || 'Zmień na tryb ciemny');
    },
  };
}

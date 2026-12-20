// Named replacements for public-page Alpine attributes that assembled strings
// or chose among nested translations. The templates call these during evaluation.

export function createPublicAttrView() {
  return {
    syncPublicDocumentChrome() {
      document.title = this.tr().pageTitle || 'blindtennis.app - live scores';
      document.documentElement.lang = this.tr().htmlLang || this.lang || 'pl';
    },

    darkModeToggleLabel() {
      return this.darkMode
        ? (this.tr().darkModeTooltip?.light || 'Zmień na tryb jasny')
        : (this.tr().darkModeTooltip?.dark || 'Zmień na tryb ciemny');
    },
  };
}

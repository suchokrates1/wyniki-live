// Brand of a series host, stamped into the page by the server. Absent on every other host.

import { formatTemplate } from '../shared/text.js';

const DEFAULT_SITE = 'blindtennis.app';

export function readSeriesBrand(doc = globalThis.document) {
  const node = doc?.getElementById?.('series-brand');
  if (!node) return null;
  try {
    const data = JSON.parse(node.textContent || '');
    return data && typeof data === 'object' ? data : null;
  } catch {
    return null;
  }
}

export function siteName(brand = readSeriesBrand()) {
  const name = String(brand?.name || '').trim();
  return name || DEFAULT_SITE;
}

export function brandedText(template, brand = readSeriesBrand()) {
  return formatTemplate(template || '', { site: siteName(brand) });
}

export function createSeriesBrandView() {
  return {
    seriesBrand: null,

    seriesHostBrand() {
      if (this.seriesBrand === null) this.seriesBrand = readSeriesBrand() || false;
      return this.seriesBrand || null;
    },

    publicSiteName() {
      return siteName(this.seriesHostBrand());
    },

    publicPageTitle() {
      const title = this.tr?.().pageTitle || '{site} - live scores';
      return brandedText(title, this.seriesHostBrand());
    },

    finalResultsNote() {
      return brandedText(this.tr?.().finalResults?.note || '', this.seriesHostBrand());
    },

    hideOrganizerFooter() {
      return !!this.seriesHostBrand();
    },

    hideSeriesMarkLogo(series) {
      const brand = this.seriesHostBrand();
      if (!brand || !series || !brand.header_logo) return false;
      if (brand.id && series.id && String(series.id) !== String(brand.id)) return false;
      const paths = [series.logo_path, series.logo_dark_path, brand.logo_path, brand.logo_dark_path, brand.header_logo];
      return paths.filter(Boolean).includes(brand.header_logo);
    },
  };
}

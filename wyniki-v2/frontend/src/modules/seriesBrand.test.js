import assert from 'node:assert/strict';
import test from 'node:test';
import { brandedText, createSeriesBrandView, readSeriesBrand, siteName } from './seriesBrand.js';
import { createSeriesMarkView } from './seriesMark.js';

test('without a brand block the site name stays blindtennis.app', () => {
  assert.equal(readSeriesBrand({ getElementById: () => null }), null);
  assert.equal(siteName(null), 'blindtennis.app');
  assert.equal(brandedText('{site} - live scores', null), 'blindtennis.app - live scores');
  assert.equal(brandedText('Played outside {site}', null), 'Played outside blindtennis.app');
});

test('a series host fills the placeholder with the series name', () => {
  const brand = { name: 'North Tour' };
  assert.equal(siteName(brand), 'North Tour');
  assert.equal(brandedText('{site} - live scores', brand), 'North Tour - live scores');
  assert.equal(brandedText('Turniej rozegrany poza {site}', brand), 'Turniej rozegrany poza North Tour');
});

test('the series logo beside a tournament is hidden when the header already shows it', () => {
  const view = {
    darkMode: false,
    ...createSeriesMarkView(),
    seriesHostBrand() {
      return { id: 1, header_logo: '/data/series-logos/north.png', logo_path: '/data/series-logos/north.png' };
    },
  };
  const series = { id: 1, name: 'North Tour', logo_path: '/data/series-logos/north.png' };
  assert.equal(view.hideSeriesMarkLogo(series), true);
  assert.equal(view.markLogo(series), null);
  view.seriesHostBrand = () => null;
  assert.equal(view.hideSeriesMarkLogo(series), false);
  assert.equal(view.markLogo(series)?.src, '/data/series-logos/north.png');
});

test('createSeriesBrandView reads a missing document as no brand', () => {
  const view = createSeriesBrandView();
  view.seriesBrand = false;
  assert.equal(view.hideOrganizerFooter(), false);
});

import { adminFetch } from './auth.js';
import { downloadSeriesZip } from '../shared/seriesExport.js';

export function createSeriesExport() {
  return {
    seriesExportStatus: '',
    seriesExportError: '',

    async downloadSeriesExport(item) {
      this.seriesExportError = '';
      this.seriesExportStatus = 'Pobieranie danych serii…';
      try {
        await downloadSeriesZip(adminFetch, `/admin/api/series/${item.id}/export`, `${item.slug || 'seria'}-export.zip`);
        this.seriesExportStatus = 'Pobrano plik z danymi serii.';
      } catch {
        this.seriesExportStatus = '';
        this.seriesExportError = 'Nie udało się pobrać danych serii. Spróbuj ponownie.';
      }
    },
  };
}

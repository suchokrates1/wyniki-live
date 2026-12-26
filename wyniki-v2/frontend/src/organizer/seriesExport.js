import { organizerFetch } from './api.js';
import { downloadSeriesZip } from '../shared/seriesExport.js';

export function createOrganizerSeriesExport() {
  return {
    exportStatus: '',
    exportError: '',

    async downloadSeriesExport() {
      const series = this.current();
      if (!series) return;
      this.exportError = '';
      this.exportStatus = this.ot('exportBusy');
      try {
        await downloadSeriesZip(
          organizerFetch,
          `/organizer/api/series/${series.id}/export`,
          `${series.slug || 'series'}-export.zip`,
        );
        this.exportStatus = this.ot('exportDone');
      } catch {
        this.exportStatus = '';
        this.exportError = this.ot('exportFailed');
      }
    },
  };
}

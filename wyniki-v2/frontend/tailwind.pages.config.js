/**
 * Tailwind for the office and admin pages, built with Vite instead of the Play CDN.
 * Same as the CDN defaults (no plugins, default theme): DaisyUI still comes from its stylesheet.
 */
export default {
  content: [
    './office.html',
    './admin.html',
    './src/**/*.js',
    // The parts office.html was split into. The other partials are not scanned yet: adding them
    // brings in rules the admin and office pages do not have today, which changes how they look.
    './src/modules/office/{login,headerNav,headerBar,planning,planningToolbar,planningBoard,groups,groupsHead,groupsSetup,groupsDraw,streams,quickInfo,history,progress,knockout,matchEditor}.html',
  ],
};
